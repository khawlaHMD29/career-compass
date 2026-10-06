import sys

from profile_confirm import LEVELS, ROLES, clean_skills

# Makes the Windows terminal print accents and symbols without crashing.
sys.stdout.reconfigure(encoding="utf-8")

import threading
from collections import OrderedDict

# thread_id -> confirmed profile. RAM only: it disappears when the program ends.
# The store is capped: when it is full, the oldest saved profile is dropped.
MAX_PROFILES = 500
_PROFILES: "OrderedDict[str, dict]" = OrderedDict()
_LOCK = threading.Lock()


def save_confirmed_profile(thread_id: str, profile: dict) -> dict:
    """Validate a profile and save it for one conversation. Raises ValueError if invalid.

    Only THREE fields are kept. The free-text summary is dropped on purpose.
    """
    if not isinstance(thread_id, str) or not thread_id.strip():
        raise ValueError("a thread id is required")
    if not isinstance(profile, dict):
        raise ValueError("the profile must be a dictionary")

    role = profile.get("target_role")
    level = profile.get("experience_level")
    if not isinstance(role, str) or role not in ROLES:
        raise ValueError(f"target_role must be one of {sorted(ROLES)}")
    if not isinstance(level, str) or level not in LEVELS:
        raise ValueError(f"experience_level must be one of {sorted(LEVELS)}")

    skills = clean_skills(profile.get("skills"))
    if not skills:
        raise ValueError("a profile needs at least one skill")

    clean = {"target_role": role, "experience_level": level, "skills": skills}
    with _LOCK:
        _PROFILES[thread_id] = clean
        _PROFILES.move_to_end(thread_id)
        while len(_PROFILES) > MAX_PROFILES:
            _PROFILES.popitem(last=False)
    return {"target_role": role, "experience_level": level, "skills": list(skills)}


def get_confirmed_profile(thread_id: str) -> dict | None:
    """Return a COPY of the profile for this conversation, or None."""
    with _LOCK:
        profile = _PROFILES.get(thread_id)
        if profile is None:
            return None
        return {
            "target_role": profile["target_role"],
            "experience_level": profile["experience_level"],
            "skills": list(profile["skills"]),
        }


def forget_profile(thread_id: str) -> bool:
    """Delete the profile of one conversation. Returns True if there was one."""
    with _LOCK:
        return _PROFILES.pop(thread_id, None) is not None


# Offline tests: no model, no network.   uv run python profile_store.py
if __name__ == "__main__":
    good = {
        "target_role": "backend developer",
        "experience_level": "entry",
        "skills": ["Python", " python ", "SQL"],
        "summary": "Perfect for every job",
    }

    saved = save_confirmed_profile("A", good)
    print("1. saved:", saved)
    assert saved["skills"] == ["Python", "SQL"]
    assert "summary" not in saved

    assert get_confirmed_profile("B") is None
    print("2. another thread sees nothing: True")

    copy = get_confirmed_profile("A")
    copy["skills"].append("Hacked")
    assert get_confirmed_profile("A")["skills"] == ["Python", "SQL"]
    print("3. changing a returned copy does not change the store: True")

    bad_profiles = [
        ("astronaut role", {**good, "target_role": "astronaut"}),
        ("list as role", {**good, "target_role": ["x"]}),
        ("godlike level", {**good, "experience_level": "godlike"}),
        ("skills as text", {**good, "skills": "Python, SQL"}),
        ("no skills", {**good, "skills": []}),
        ("too many skills", {**good, "skills": [f"skill{i}" for i in range(20)]}),
        ("not a dictionary", "hello"),
    ]
    for label, bad in bad_profiles:
        try:
            save_confirmed_profile("C", bad)
        except ValueError as error:
            print(f"4. {label} -> rejected: {error}")
        else:
            raise AssertionError(f"'{label}' should have been rejected")
    assert get_confirmed_profile("C") is None

    assert forget_profile("A") is True
    assert forget_profile("A") is False
    print("5. forget works: True")
    print("ALL PROFILE STORE CHECKS PASSED")