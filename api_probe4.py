import sys
import uuid

from fastapi.testclient import TestClient

import api
from api import app
from profile_store import forget_profile

sys.stdout.reconfigure(encoding="utf-8")

client = TestClient(app)
failures: list[str] = []


def new_id() -> str:
    return uuid.uuid4().hex  # 32 hexadecimal characters


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("[PASS] " if ok else "[FAIL] ") + name)
    if not ok:
        print(f"         -> {detail}")
        failures.append(name)


def state_status(thread_id: str) -> int:
    return client.get("/api/state", headers={"X-Thread-ID": thread_id}).status_code


print("--- A. Thread id rules ---")
code = state_status("short-id-123")
check("A1 a short id is refused", code == 400, f"status {code}")
low, high = state_status("a" * 31), state_status("a" * 32)
check("A2 31 characters are refused, 32 are accepted", (low, high) == (400, 200), f"statuses {low}, {high}")
code = state_status("../" + "a" * 40)
check("A3 an id with a path-like prefix is refused", code == 400, f"status {code}")
code = state_status("a" * 121)
check("A4 an id longer than 120 characters is refused", code == 400, f"status {code}")

print()
print("--- B. The thread registry ---")
api._THREAD_STATE.clear()
statuses = {client.get("/api/state", headers={"X-Thread-ID": new_id()}).status_code for _ in range(20)}
check("B1 reading /api/state creates no entries",
      statuses == {200} and len(api._THREAD_STATE) == 0,
      f"statuses {statuses}, entries {len(api._THREAD_STATE)}")

api._THREAD_STATE.clear()
for number in range(600):
    api.state_for(f"cap-{number:04d}")
check("B2 the registry is capped at 500 and drops the oldest",
      len(api._THREAD_STATE) == 500
      and "cap-0000" not in api._THREAD_STATE
      and "cap-0599" in api._THREAD_STATE,
      f"entries {len(api._THREAD_STATE)}")

api._THREAD_STATE.clear()
api.state_for("keep-me")
for number in range(499):
    api.state_for(f"filler-{number:04d}")
api.state_for("keep-me")  # using a thread makes it the newest
for number in range(100):
    api.state_for(f"later-{number:04d}")
check("B3 a recently used thread survives eviction",
      "keep-me" in api._THREAD_STATE and "filler-0000" not in api._THREAD_STATE)
api._THREAD_STATE.clear()

print()
print("--- C. The normal flow still works ---")
a, b = new_id(), new_id()
good = {"target_role": "backend developer", "skills": ["Python", "SQL"],
        "experience_level": "entry", "summary": "Probe profile"}
try:
    r = client.post("/api/profile/confirm", headers={"X-Thread-ID": a}, json={"profile": good})
    check("C1 a valid profile is confirmed", r.status_code == 200, f"status {r.status_code}: {r.text[:100]}")
    r = client.get("/api/profile", headers={"X-Thread-ID": a})
    check("C2 it can be read back by the same thread", r.status_code == 200, f"status {r.status_code}")
    r = client.get("/api/profile", headers={"X-Thread-ID": b})
    check("C3 another thread cannot read it", r.status_code == 404, f"status {r.status_code}")
    r = client.post("/api/jobs/match", headers={"X-Thread-ID": b})
    check("C4 matching without a confirmed profile is refused", r.status_code == 404, f"status {r.status_code}")
finally:
    forget_profile(a)
    forget_profile(b)

print()
print("--- D. CORS ---")
for origin, expected in (("http://127.0.0.1:5173", "http://127.0.0.1:5173"),
                         ("http://localhost:5173", "http://localhost:5173"),
                         ("https://evil.example", None)):
    got = client.get("/health", headers={"Origin": origin}).headers.get("access-control-allow-origin")
    check(f"D {origin}", got == expected, f"allow-origin was {got!r}")

print()
if failures:
    print("FAILED:", ", ".join(failures))
    sys.exit(1)
print("ALL API CHECKS PASSED")