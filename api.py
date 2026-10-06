"""Small HTTP adapter around the existing CareerCompass MVP."""

from __future__ import annotations

import re
from typing import Any

import httpx
from fastapi import FastAPI, File, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from cv_reader import MAX_FILE_BYTES, load_cv_text
from fastapi.concurrency import run_in_threadpool
from jobs_data import load_jobs
from match_jobs import match_jobs, safe_https_url
from profile_builder import Profile, build_profile
from profile_store import get_confirmed_profile, save_confirmed_profile
from resources import recommend_resources
from search_intent import SearchIntent, extract_search_intent, filter_jobs

app = FastAPI(title="CareerCompass API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "X-Thread-ID"],
)


class ProfileConfirmation(BaseModel):
    profile: Profile


class JobSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=100)
    limit: int = Field(default=10, ge=1, le=10)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


import threading
from collections import OrderedDict

_THREAD_STATE: "OrderedDict[str, dict[str, Any]]" = OrderedDict()
_THREAD_STATE_LOCK = threading.Lock()
_MAX_THREADS = 500          # the registry keeps at most this many threads
MIN_THREAD_ID_CHARS = 32    # a thread id is a secret, so it must be long
_MAX_CHAT_TURNS = 20

# Rate limits for the endpoints that call Gemini (each call costs money).
# The GLOBAL limit is the one that bounds the total cost. The per-thread limit
# stops one browser tab from looping, but a client can invent new thread ids,
# so on its own it is not a defense.
import time
from collections import deque

MODEL_CALLS_PER_THREAD = 6
MODEL_CALLS_GLOBAL = 30
MODEL_WINDOW_SECONDS = 60
_model_calls_by_thread: dict[str, deque] = {}
_model_calls_global: deque = deque()
_RATE_LOCK = threading.Lock()


def rate_limit_model_calls(thread_id: str) -> None:
    """Raise HTTP 429 if there were too many model-calling requests in the last minute."""
    now = time.monotonic()
    cutoff = now - MODEL_WINDOW_SECONDS
    with _RATE_LOCK:
        while _model_calls_global and _model_calls_global[0] <= cutoff:
            _model_calls_global.popleft()
        for key in [k for k, d in _model_calls_by_thread.items() if not d or d[-1] <= cutoff]:
            del _model_calls_by_thread[key]
        calls = _model_calls_by_thread.get(thread_id)
        if calls is not None:
            while calls and calls[0] <= cutoff:
                calls.popleft()
        if len(_model_calls_global) >= MODEL_CALLS_GLOBAL or (
            calls is not None and len(calls) >= MODEL_CALLS_PER_THREAD
        ):
            raise HTTPException(
                status_code=429,
                detail="Too many requests. Please wait a minute and try again.",
                headers={"Retry-After": str(MODEL_WINDOW_SECONDS)},
            )
        # Only allowed calls are recorded, so refused calls cannot grow memory.
        _model_calls_global.append(now)
        _model_calls_by_thread.setdefault(thread_id, deque()).append(now)


def thread_id_or_default(thread_id: str | None) -> str:
    value = (thread_id or "").strip()
    if not (MIN_THREAD_ID_CHARS <= len(value) <= 120) or not re.fullmatch(r"[A-Za-z0-9._:-]+", value):
        raise HTTPException(status_code=400, detail="A valid X-Thread-ID header is required.")
    return value


def public_profile(profile: Profile | dict[str, Any]) -> dict[str, Any]:
    return profile.model_dump() if isinstance(profile, Profile) else dict(profile)


def clean_job(job: dict[str, Any]) -> dict[str, Any]:
    return {
        "title": str(job.get("title") or "Untitled role"),
        "company": str(job.get("company_name") or "Company not listed"),
        "location": str(job.get("candidate_required_location") or "Location not listed"),
        "job_type": str(job.get("job_type") or "Not listed"),
        "salary": str(job.get("salary") or "Not listed"),
        "tags": [str(tag).strip() for tag in (job.get("tags") or [])[:12]],
        "url": safe_https_url(job.get("url")),
        "description": str(job.get("description") or ""),
    }


def new_state() -> dict[str, Any]:
    return {"messages": [], "intent": None, "jobs": [], "matches": None}


def peek_state(thread_id: str) -> dict[str, Any] | None:
    """Read a thread's state WITHOUT creating it."""
    with _THREAD_STATE_LOCK:
        return _THREAD_STATE.get(thread_id)


def state_for(thread_id: str) -> dict[str, Any]:
    """Get a thread's state, creating it if needed. The registry is capped: the oldest threads are dropped."""
    with _THREAD_STATE_LOCK:
        state = _THREAD_STATE.get(thread_id)
        if state is None:
            state = new_state()
            _THREAD_STATE[thread_id] = state
            while len(_THREAD_STATE) > _MAX_THREADS:
                _THREAD_STATE.popitem(last=False)
        else:
            _THREAD_STATE.move_to_end(thread_id)
        return state


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/profile/analyze")
async def analyze_cv(
    file: UploadFile = File(...),
    x_thread_id: str | None = Header(default=None),
) -> dict[str, Any]:
    thread_id = thread_id_or_default(x_thread_id)
    filename = file.filename or ""
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Please upload a PDF CV.")
    content = await file.read(MAX_FILE_BYTES + 1)
    if len(content) > MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail="The CV is larger than the 5 MB limit.")
    rate_limit_model_calls(thread_id)
    temporary_path = None
    try:
        import tempfile
        from pathlib import Path

        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as temporary:
            temporary.write(content)
            temporary_path = Path(temporary.name)
        cv = await run_in_threadpool(load_cv_text, temporary_path)
        result = await run_in_threadpool(build_profile, cv)
        return {
            "profile": public_profile(result.profile),
            "warnings": result.warnings,
            "needs_review": result.needs_review,
            "truncated": cv.truncated,
            "flagged_lines": len(cv.flagged),
        }
    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail="CV analysis could not be completed. Please check your PDF and try again.",
        ) from error
    except Exception as error:
        raise HTTPException(
            status_code=502,
            detail="CV analysis could not be completed. Please try again.",
        ) from error
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


@app.post("/api/profile/confirm")
def confirm_profile(
    request: ProfileConfirmation,
    x_thread_id: str | None = Header(default=None),
) -> dict[str, Any]:
    thread_id = thread_id_or_default(x_thread_id)
    try:
        saved = save_confirmed_profile(thread_id, request.profile.model_dump())
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return {"profile": saved, "thread_id": thread_id}


@app.get("/api/profile")
def current_profile(x_thread_id: str | None = Header(default=None)) -> dict[str, Any]:
    thread_id = thread_id_or_default(x_thread_id)
    profile = get_confirmed_profile(thread_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="No confirmed profile exists for this thread.")
    return {"profile": profile, "thread_id": thread_id}


@app.post("/api/jobs/search")
def search_jobs(
    request: JobSearchRequest,
    x_thread_id: str | None = Header(default=None),
) -> dict[str, Any]:
    query = request.query.strip()
    intent = extract_search_intent(query)
    thread_id = thread_id_or_default(x_thread_id)
    try:
        jobs = load_jobs()
    except (httpx.HTTPError, ValueError) as error:
        raise HTTPException(status_code=503, detail="The job service is unavailable. Try again later.") from error
    filtered = filter_jobs(jobs, intent)
    filtered.sort(key=lambda job: sum(skill.lower() in f"{job.title} {job.description}".lower() for skill in intent.skills), reverse=True)
    state = state_for(thread_id)
    state["intent"] = intent.model_dump()
    state["jobs"] = [job.model_dump() for job in filtered]
    return {
        "query": query,
        "intent": intent.model_dump(),
        "total": len(filtered),
        "jobs": [job.model_dump() for job in filtered[: request.limit]],
    }


_MATCH_WORD = re.compile(r"\b(match|matches|matching|fit|fits|suit|suits)\b")
_PERSONAL_WORD = re.compile(r"\b(my|me|mine)\b")
_SEARCH_WORDS = ("find", "search", "internship", "jobs", "opportunities")


def route_message(lowered: str) -> str:
    """Decide which branch of /api/chat handles a (lowercased) message."""
    if "only" in lowered and ("europe" in lowered or "germany" in lowered or "france" in lowered):
        return "location"
    has_learn = "learn" in lowered or "missing" in lowered
    has_search = any(word in lowered for word in _SEARCH_WORDS)
    # "Which jobs fit my profile?" is a matching request even though it says "jobs".
    if _MATCH_WORD.search(lowered) and not has_learn:
        if not has_search or _PERSONAL_WORD.search(lowered):
            return "match"
    if has_search:
        return "search"
    if has_learn:
        return "learn"
    return "help"


@app.post("/api/chat")
def chat(
    request: ChatRequest,
    x_thread_id: str | None = Header(default=None),
) -> dict[str, Any]:
    """A small dynamic supervisor over existing typed capabilities."""
    thread_id = thread_id_or_default(x_thread_id)
    state = state_for(thread_id)
    message = " ".join(request.message.split())
    state["messages"].append({"role": "user", "content": message})
    if len(state["messages"]) > _MAX_CHAT_TURNS:
        state["messages"] = state["messages"][-_MAX_CHAT_TURNS:]
    lowered = message.lower()
    route = route_message(lowered)
    if route == "location":
        previous = SearchIntent.model_validate(state["intent"]) if state["intent"] else extract_search_intent(message)
        updated = previous.model_copy(update={"location": "Europe" if "europe" in lowered else ("Germany" if "germany" in lowered else "France")})
        state["intent"] = updated.model_dump()
        try:
            state["jobs"] = [job.model_dump() for job in filter_jobs(load_jobs(), updated)]
        except (httpx.HTTPError, ValueError) as error:
            raise HTTPException(status_code=503, detail="The job service is unavailable. Try again later.") from error
        response = f"Updated this thread to only show opportunities in {updated.location}."
        result = {"intent": updated.model_dump(), "jobs": state["jobs"], "total": len(state["jobs"])}
    elif route == "search":
        intent = extract_search_intent(message)
        state["intent"] = intent.model_dump()
        try:
            filtered = filter_jobs(load_jobs(), intent)
        except (httpx.HTTPError, ValueError) as error:
            raise HTTPException(status_code=503, detail="The job service is unavailable. Try again later.") from error
        state["jobs"] = [job.model_dump() for job in filtered]
        response = (
            f"I understood: {intent.opportunity_type} opportunities, "
            f"{intent.work_mode} work, {', '.join(intent.skills) or 'role unspecified'}, "
            f"location {intent.location or 'anywhere'}."
        )
        result = {"intent": intent.model_dump(), "jobs": state["jobs"], "total": len(state["jobs"])}
    elif route == "learn":
        profile = get_confirmed_profile(thread_id)
        gaps = state.get("matches", {}).get("skill_gaps", []) if state.get("matches") else []
        skills = [gap["skill"] for gap in gaps]
        response = "Here are grounded next steps based on your current matches."
        result = {"recommendations": recommend_resources(skills), "profile": profile}
    elif route == "match":
        profile = get_confirmed_profile(thread_id)
        if not profile:
            response = "Confirm your CV profile first, then I can compare opportunities against it."
            result = {}
        else:
            rate_limit_model_calls(thread_id)
            try:
                report, notes, pool_size, sent = match_jobs(profile)
            except (httpx.HTTPError, ValueError) as error:
                raise HTTPException(status_code=503, detail="The job service is unavailable. Try again later.") from error
            except Exception as error:
                raise HTTPException(status_code=502, detail="Job matching could not be completed.") from error
            state["matches"] = {"matches": [item.model_dump() for item in report.matches], "skill_gaps": [gap.model_dump() for gap in report.skill_gaps]}
            response = f"I found {len(report.matches)} ranked matches and {len(report.skill_gaps)} recurring skill gaps."
            result = {**state["matches"], "notes": notes, "pool_size": pool_size, "sent_to_model": sent}
    else:
        response = "I can analyze your CV, search constrained opportunities, match your profile, or recommend what to learn."
        result = {}
    state["messages"].append({"role": "assistant", "content": response})
    return {"thread_id": thread_id, "response": response, **result}


@app.get("/api/state")
def get_state(x_thread_id: str | None = Header(default=None)) -> dict[str, Any]:
    thread_id = thread_id_or_default(x_thread_id)
    state = peek_state(thread_id)
    if state is None:
        return {"thread_id": thread_id, "intent": None, "message_count": 0}
    return {"thread_id": thread_id, "intent": state["intent"], "message_count": len(state["messages"])}


@app.post("/api/jobs/match")
def match_profile(x_thread_id: str | None = Header(default=None)) -> dict[str, Any]:
    thread_id = thread_id_or_default(x_thread_id)
    profile = get_confirmed_profile(thread_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="Confirm a CV profile before matching jobs.")
    rate_limit_model_calls(thread_id)
    try:
        report, notes, pool_size, sent = match_jobs(profile)
    except (httpx.HTTPError, ValueError) as error:
        raise HTTPException(status_code=503, detail="The job service is unavailable. Try again later.") from error
    except Exception as error:
        raise HTTPException(status_code=502, detail="Job matching could not be completed.") from error
    payload = {
        "matches": [match.model_dump() for match in report.matches],
        "skill_gaps": [gap.model_dump() for gap in report.skill_gaps],
        "notes": notes,
        "pool_size": pool_size,
        "sent_to_model": sent,
        "profile": profile,
    }
    state_for(thread_id)["matches"] = payload
    return payload
