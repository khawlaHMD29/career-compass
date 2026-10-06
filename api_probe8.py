import sys
import uuid

sys.stdout.reconfigure(encoding="utf-8")

from fastapi.testclient import TestClient

import api
import profile_store
from api import app
from schemas import MatchReport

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


print("--- A. Message routing (a pure function, no model call) ---")
cases = [
    ("Which jobs fit my profile?", "match"),
    ("Match my profile", "match"),
    ("Which of these jobs matches me?", "match"),
    ("Find me python internships", "search"),
    ("Find remote Python jobs", "search"),
    ("Find jobs that match python", "search"),
    ("What should I learn next?", "learn"),
    ("What am I missing for backend?", "learn"),
    ("What should I learn to fit my profile?", "learn"),
    ("Show internships only in Europe", "location"),
    ("Hello", "help"),
    ("That is a real benefit", "help"),
]
for text, expected in cases:
    got = api.route_message(text.lower())
    check(f"A {text!r} -> {expected}", got == expected, f"routed to {got!r}")

client = TestClient(app)
original_match = api.match_jobs

print()
print("--- B. The chat endpoint ---")
fresh, ok_thread, boom_thread, down_thread = new_id(), new_id(), new_id(), new_id()
try:
    reset_limiter()
    r = client.post("/api/chat", headers={"X-Thread-ID": fresh}, json={"message": "Which jobs fit my profile?"})
    check("B1 'Which jobs fit my profile?' with no profile asks for confirmation",
          r.status_code == 200 and r.json().get("response", "").startswith("Confirm your CV profile"),
          f"{r.status_code}: {r.text[:120]}")

    profile_store.save_confirmed_profile(ok_thread, GOOD)
    api.match_jobs = lambda profile: (MatchReport(matches=[], skill_gaps=[]), [], 0, 0)
    r = client.post("/api/chat", headers={"X-Thread-ID": ok_thread}, json={"message": "Which jobs fit my profile?"})
    check("B2 with a profile, that question reaches the match branch",
          r.status_code == 200 and "ranked matches" in r.json().get("response", ""),
          f"{r.status_code}: {r.text[:120]}")

    def boom(profile):
        raise RuntimeError("model exploded")

    profile_store.save_confirmed_profile(boom_thread, GOOD)
    api.match_jobs = boom
    r = client.post("/api/chat", headers={"X-Thread-ID": boom_thread}, json={"message": "match my profile"})
    check("B3 a model failure becomes a readable 502, not a bare 500",
          r.status_code == 502 and "could not be completed" in r.text, f"{r.status_code}: {r.text[:120]}")
    check("B4 the error text does not leak the exception message",
          "exploded" not in r.text and "RuntimeError" not in r.text)

    def down(profile):
        raise ValueError("job service down")

    profile_store.save_confirmed_profile(down_thread, GOOD)
    api.match_jobs = down
    r = client.post("/api/chat", headers={"X-Thread-ID": down_thread}, json={"message": "match my profile"})
    check("B5 a job service failure becomes a readable 503", r.status_code == 503, f"{r.status_code}: {r.text[:120]}")
finally:
    api.match_jobs = original_match
    for thread in (fresh, ok_thread, boom_thread, down_thread):
        profile_store.forget_profile(thread)
    reset_limiter()

print()
if failures:
    print("FAILED:", ", ".join(failures))
    sys.exit(1)
print("ALL ROUTING CHECKS PASSED")