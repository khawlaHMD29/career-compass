import sys
import threading
import time
import types
import uuid
from collections import deque

sys.stdout.reconfigure(encoding="utf-8")

from fastapi import HTTPException
from fastapi.testclient import TestClient

import api
import profile_store
from api import app

failures: list[str] = []

GOOD = {"target_role": "backend developer", "skills": ["Python", "SQL"],
        "experience_level": "entry", "summary": "x"}


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("[PASS] " if ok else "[FAIL] ") + name)
    if not ok:
        print(f"         -> {detail}")
        failures.append(name)


def new_id() -> str:
    return uuid.uuid4().hex


def reset_limiter() -> None:
    with api._RATE_LOCK:
        api._model_calls_global.clear()
        api._model_calls_by_thread.clear()


def timing_check():
    """Does a slow model call in /api/profile/analyze freeze other requests?"""
    if not (hasattr(api, "build_profile") and hasattr(api, "load_cv_text")):
        print("skipped: api.py does not expose build_profile / load_cv_text under those names")
        return None

    def slow_build(cv):
        time.sleep(2)  # pretend Gemini takes 2 seconds
        return types.SimpleNamespace(profile=dict(GOOD), warnings=[], needs_review=False)

    fake_cv = types.SimpleNamespace(truncated=False, flagged=[])
    original = (api.load_cv_text, api.build_profile)
    api.load_cv_text = lambda path: fake_cv
    api.build_profile = slow_build
    result = {}
    try:
        # Inside `with`, requests share ONE event loop, as in a real server.
        with TestClient(app) as shared:
            def upload():
                result["status"] = shared.post(
                    "/api/profile/analyze", headers={"X-Thread-ID": new_id()},
                    files={"file": ("cv.pdf", b"%PDF-1.4 tiny", "application/pdf")},
                ).status_code

            worker = threading.Thread(target=upload)
            worker.start()
            time.sleep(0.5)
            begin = time.time()
            shared.get("/health")
            result["health"] = time.time() - begin
            worker.join()
    finally:
        api.load_cv_text, api.build_profile = original
    return result.get("status"), result.get("health")


if "--timing-only" in sys.argv:
    outcome = timing_check()
    if outcome:
        status, latency = outcome
        print(f"upload status: {status}")
        print(f"/health answered after {latency:.2f} s while a 2 s model call was running")
    sys.exit(0)

client = TestClient(app)

print("--- A. The rate limiter itself ---")
reset_limiter()
thread = new_id()
for _ in range(api.MODEL_CALLS_PER_THREAD):
    api.rate_limit_model_calls(thread)
try:
    api.rate_limit_model_calls(thread)
    blocked = None
except HTTPException as error:
    blocked = error
check("A1 a thread gets its quota, then HTTP 429",
      blocked is not None and blocked.status_code == 429,
      "the extra call was not refused")
check("A2 the 429 carries a Retry-After header",
      blocked is not None and "Retry-After" in (blocked.headers or {}))
try:
    api.rate_limit_model_calls(new_id())
    other_ok = True
except HTTPException:
    other_ok = False
check("A3 another thread is not affected", other_ok)

reset_limiter()
for _ in range(api.MODEL_CALLS_GLOBAL):
    api.rate_limit_model_calls(new_id())
try:
    api.rate_limit_model_calls(new_id())
    global_blocked = False
except HTTPException:
    global_blocked = True
check("A4 the global quota blocks even brand-new thread ids", global_blocked)

for _ in range(50):
    try:
        api.rate_limit_model_calls(new_id())
    except HTTPException:
        pass
check("A5 refused calls create no entries (rotating ids cannot grow memory)",
      len(api._model_calls_by_thread) <= api.MODEL_CALLS_GLOBAL,
      f"{len(api._model_calls_by_thread)} entries")

reset_limiter()
old = time.monotonic() - api.MODEL_WINDOW_SECONDS - 5
thread = new_id()
api._model_calls_by_thread[thread] = deque([old] * api.MODEL_CALLS_PER_THREAD)
api._model_calls_global.extend([old] * api.MODEL_CALLS_GLOBAL)
try:
    api.rate_limit_model_calls(thread)
    expired_ok = True
except HTTPException:
    expired_ok = False
check("A6 calls older than the window stop counting", expired_ok)
reset_limiter()

print()
print("--- B. The endpoints use the limiter (no model call is made) ---")


def fill(thread_id: str) -> None:
    now = time.monotonic()
    api._model_calls_by_thread[thread_id] = deque([now] * api.MODEL_CALLS_PER_THREAD)


a, b, c, d = new_id(), new_id(), new_id(), new_id()
try:
    profile_store.save_confirmed_profile(a, GOOD)
    fill(a)
    r = client.post("/api/jobs/match", headers={"X-Thread-ID": a})
    check("B1 /api/jobs/match answers 429 when the quota is used", r.status_code == 429, f"status {r.status_code}")
    check("B2 the 429 response has a Retry-After header", bool(r.headers.get("retry-after")))

    r = client.post("/api/chat", headers={"X-Thread-ID": a}, json={"message": "match my profile"})
    check("B3 the match branch of /api/chat answers 429", r.status_code == 429, f"status {r.status_code}")

    fill(b)
    r = client.post("/api/profile/analyze", headers={"X-Thread-ID": b},
                    files={"file": ("cv.pdf", b"%PDF-1.4 tiny", "application/pdf")})
    check("B4 /api/profile/analyze answers 429", r.status_code == 429, f"status {r.status_code}")

    fill(c)
    r = client.post("/api/jobs/match", headers={"X-Thread-ID": c})
    check("B5 with no confirmed profile the answer is still 404, not 429", r.status_code == 404, f"status {r.status_code}")
finally:
    profile_store.forget_profile(a)
    reset_limiter()

print()
print("--- C. The profile store cap ---")
profile_store._PROFILES.clear()
for number in range(profile_store.MAX_PROFILES + 100):
    profile_store.save_confirmed_profile(f"cap-{number:04d}", GOOD)
check("C1 the store keeps at most MAX_PROFILES and drops the oldest",
      len(profile_store._PROFILES) == profile_store.MAX_PROFILES
      and "cap-0000" not in profile_store._PROFILES
      and f"cap-{profile_store.MAX_PROFILES + 99:04d}" in profile_store._PROFILES,
      f"{len(profile_store._PROFILES)} entries")

profile_store._PROFILES.clear()
profile_store.save_confirmed_profile("keep-me", GOOD)
for number in range(profile_store.MAX_PROFILES - 1):
    profile_store.save_confirmed_profile(f"filler-{number:04d}", GOOD)
profile_store.save_confirmed_profile("keep-me", GOOD)  # saving again makes it the newest
for number in range(100):
    profile_store.save_confirmed_profile(f"later-{number:04d}", GOOD)
check("C2 a profile saved again survives eviction",
      "keep-me" in profile_store._PROFILES and "filler-0000" not in profile_store._PROFILES)
profile_store._PROFILES.clear()

print()
print("--- D. The event loop stays free during a slow upload ---")
reset_limiter()
outcome = timing_check()
if outcome is None:
    print("skipped")
else:
    status, latency = outcome
    check("D1 the upload itself still succeeds", status == 200, f"status {status}")
    check("D2 /health answers quickly while a 2 s model call runs",
          latency is not None and latency < 1.0, f"/health took {latency:.2f} s")
reset_limiter()

print()
print("--- E. How /api/chat routes messages (for information, no model call) ---")
fresh = new_id()
for text in ["Which jobs fit my profile?", "Match my profile", "What should I learn next?",
             "Find me python internships"]:
    r = client.post("/api/chat", headers={"X-Thread-ID": fresh}, json={"message": text})
    answer = r.json().get("response", r.text)[:75] if r.status_code == 200 else r.text[:75]
    print(f"{text!r}\n   -> {r.status_code}: {answer}")

print()
if failures:
    print("FAILED:", ", ".join(failures))
    sys.exit(1)
print("ALL API CHECKS PASSED")