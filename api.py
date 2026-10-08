"""Small HTTP adapter around the existing CareerCompass MVP."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, File, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from cv_reader import MAX_FILE_BYTES, load_cv_text
from fastapi.concurrency import run_in_threadpool
import career_services
from career_context import CareerContext
from profile_builder import Profile, build_profile
from profile_store import save_confirmed_profile
from search_intent import SearchIntent, extract_search_intent, merge_search_intents

app = FastAPI(title="CareerCompass API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_origin_regex=r"^http://(?:localhost|127\.0\.0\.1):\d{1,5}$",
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


def rate_limit_model_calls(thread_id: str, cost: int = 1) -> None:
    """Reserve model-call capacity or raise HTTP 429 before any call starts."""
    if cost < 1:
        raise ValueError("model call cost must be positive")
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
        if len(_model_calls_global) + cost > MODEL_CALLS_GLOBAL or (
            calls is not None and len(calls) + cost > MODEL_CALLS_PER_THREAD
        ):
            raise HTTPException(
                status_code=429,
                detail="Too many requests. Please wait a minute and try again.",
                headers={"Retry-After": str(MODEL_WINDOW_SECONDS)},
            )
        # Only allowed calls are recorded, so refused calls cannot grow memory.
        _model_calls_global.extend([now] * cost)
        _model_calls_by_thread.setdefault(thread_id, deque()).extend([now] * cost)


def thread_id_or_default(thread_id: str | None) -> str:
    value = (thread_id or "").strip()
    if not (MIN_THREAD_ID_CHARS <= len(value) <= 120) or not re.fullmatch(r"[A-Za-z0-9._:-]+", value):
        raise HTTPException(status_code=400, detail="A valid X-Thread-ID header is required.")
    return value


def public_profile(profile: Profile | dict[str, Any]) -> dict[str, Any]:
    return profile.model_dump() if isinstance(profile, Profile) else dict(profile)


def cv_read_error_detail(error: ValueError) -> str:
    """Map known reader failures to fixed, actionable messages without leaking details."""
    lowered = str(error).lower()
    if "password-protected" in lowered or "encrypted" in lowered:
        return "This PDF is password-protected. Remove the password and upload it again."
    if "no readable text" in lowered:
        return "No readable text was found. Upload a text-based PDF rather than a scanned image."
    return "The PDF could not be read. Export it as a standard PDF and try again."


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
        try:
            cv = await run_in_threadpool(load_cv_text, temporary_path)
        except ValueError as error:
            raise HTTPException(status_code=400, detail=cv_read_error_detail(error)) from error
        try:
            result = await run_in_threadpool(build_profile, cv)
        except Exception as error:
            raise HTTPException(
                status_code=502,
                detail="CV analysis could not be completed. Please try again.",
            ) from error
        return {
            "profile": public_profile(result.profile),
            "warnings": result.warnings,
            "needs_review": result.needs_review,
            "truncated": cv.truncated,
            "flagged_lines": len(cv.flagged),
        }
    except HTTPException:
        raise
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
    profile = career_services.confirmed_profile(CareerContext(thread_id, "browser"))
    if profile is None:
        raise HTTPException(status_code=404, detail="No confirmed profile exists for this thread.")
    return {"profile": profile, "thread_id": thread_id}


@app.post("/api/jobs/search")
def search_jobs(
    request: JobSearchRequest,
    x_thread_id: str | None = Header(default=None),
) -> dict[str, Any]:
    thread_id = thread_id_or_default(x_thread_id)
    context = CareerContext(thread_id, "browser")
    state = state_for(thread_id)
    previous = SearchIntent.model_validate(state["intent"]) if state["intent"] else None
    intent = merge_search_intents(previous, extract_search_intent(request.query))
    profile = career_services.confirmed_profile(context)
    try:
        search = career_services.search_with_intent(
            context,
            intent,
            query=request.query,
            profile=profile,
        )
    except (httpx.HTTPError, ValueError) as error:
        raise HTTPException(status_code=503, detail="The job service is unavailable. Try again later.") from error
    state["intent"] = search.intent.model_dump()
    state["jobs"] = [job.model_dump() for job in search.jobs]
    return {
        "query": search.query,
        "intent": search.intent.model_dump(),
        "total": len(search.jobs),
        "jobs": [job.model_dump() for job in search.jobs[: request.limit]],
        "unavailable_sources": [failure.source for failure in search.source_failures],
        "personalized": search.personalized,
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
    context = CareerContext(thread_id, "browser")
    state = state_for(thread_id)
    message = " ".join(request.message.split())
    state["messages"].append({"role": "user", "content": message})
    if len(state["messages"]) > _MAX_CHAT_TURNS:
        state["messages"] = state["messages"][-_MAX_CHAT_TURNS:]
    lowered = message.lower()
    route = route_message(lowered)
    if route == "location":
        previous = SearchIntent.model_validate(state["intent"]) if state["intent"] else None
        updated = merge_search_intents(previous, extract_search_intent(message))
        try:
            search = career_services.search_with_intent(
                context,
                updated,
                query=message,
                profile=career_services.confirmed_profile(context),
            )
        except (httpx.HTTPError, ValueError) as error:
            raise HTTPException(status_code=503, detail="The job service is unavailable. Try again later.") from error
        state["intent"] = search.intent.model_dump()
        state["jobs"] = [job.model_dump() for job in search.jobs]
        response = f"Updated this thread to only show opportunities in {updated.location}."
        result = {"intent": updated.model_dump(), "jobs": state["jobs"], "total": len(state["jobs"]), "personalized": search.personalized, "unavailable_sources": [failure.source for failure in search.source_failures]}
    elif route == "search":
        previous = SearchIntent.model_validate(state["intent"]) if state["intent"] else None
        intent = merge_search_intents(previous, extract_search_intent(message))
        try:
            search = career_services.search_with_intent(
                context,
                intent,
                query=message,
                profile=career_services.confirmed_profile(context),
            )
        except (httpx.HTTPError, ValueError) as error:
            raise HTTPException(status_code=503, detail="The job service is unavailable. Try again later.") from error
        intent = search.intent
        state["intent"] = intent.model_dump()
        state["jobs"] = [job.model_dump() for job in search.jobs]
        focus = intent.role or ", ".join(intent.skills) or "role unspecified"
        location = (
            f"{intent.location} or remote"
            if intent.remote_or_location
            else (intent.location or "anywhere")
        )
        response = (
            f"I understood: {intent.opportunity_type} opportunities, "
            f"{intent.work_mode} work, {focus}, location {location}."
        )
        result = {"intent": intent.model_dump(), "jobs": state["jobs"], "total": len(state["jobs"]), "personalized": search.personalized, "unavailable_sources": [failure.source for failure in search.source_failures]}
    elif route == "learn":
        profile = career_services.confirmed_profile(context)
        gaps = state.get("matches", {}).get("skill_gaps", []) if state.get("matches") else []
        response = "Here are grounded next steps based on your current matches."
        result = {"recommendations": career_services.recommendations_for_gaps(context, gaps), "profile": profile}
    elif route == "match":
        profile = career_services.confirmed_profile(context)
        if not profile:
            response = "Confirm your CV profile first, then I can compare opportunities against it."
            result = {}
        else:
            rate_limit_model_calls(thread_id, cost=2)
            try:
                matched = career_services.match_confirmed_profile(context, profile=profile)
            except (httpx.HTTPError, ValueError) as error:
                raise HTTPException(status_code=503, detail="The job service is unavailable. Try again later.") from error
            except Exception as error:
                raise HTTPException(status_code=502, detail="Job matching could not be completed.") from error
            report = matched.report
            state["matches"] = {"matches": [item.model_dump() for item in report.matches], "skill_gaps": [gap.model_dump() for gap in report.skill_gaps]}
            response = f"I found {len(report.matches)} ranked matches and {len(report.skill_gaps)} recurring skill gaps."
            result = {**state["matches"], "notes": list(matched.notes), "pool_size": matched.pool_size, "sent_to_model": matched.sent_to_model, "model_calls": matched.model_calls, "unavailable_sources": [failure.source for failure in matched.source_failures]}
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
    context = CareerContext(thread_id, "browser")
    profile = career_services.confirmed_profile(context)
    if profile is None:
        raise HTTPException(status_code=404, detail="Confirm a CV profile before matching jobs.")
    rate_limit_model_calls(thread_id, cost=2)
    try:
        matched = career_services.match_confirmed_profile(context, profile=profile)
    except (httpx.HTTPError, ValueError) as error:
        raise HTTPException(status_code=503, detail="The job service is unavailable. Try again later.") from error
    except Exception as error:
        raise HTTPException(status_code=502, detail="Job matching could not be completed.") from error
    report = matched.report
    payload = {
        "matches": [match.model_dump() for match in report.matches],
        "skill_gaps": [gap.model_dump() for gap in report.skill_gaps],
        "notes": list(matched.notes),
        "pool_size": matched.pool_size,
        "sent_to_model": matched.sent_to_model,
        "model_calls": matched.model_calls,
        "profile": profile,
        "unavailable_sources": [failure.source for failure in matched.source_failures],
    }
    state_for(thread_id)["matches"] = payload
    return payload


# Production containers build the React app into this directory. Mounting it
# last keeps every /api route and /docs owned by FastAPI while serving one
# same-origin application from Render.
FRONTEND_DIST = Path(__file__).parent / "frontend" / "dist"
if FRONTEND_DIST.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
