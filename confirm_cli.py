import sys

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from cv_reader import load_cv_text
from profile_builder import build_profile
from profile_confirm import LEVELS, ROLES, build_graph, waiting_payload

# Makes the Windows terminal print accents and symbols without crashing.
sys.stdout.reconfigure(encoding="utf-8")


def read(prompt: str):
    """Read one line. Returns None if the input is closed (Ctrl+C or Ctrl+Z)."""
    try:
        return input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        return None


def ask_reply(profile: dict) -> dict:
    """Ask the user what to do with the profile and build the reply."""
    while True:
        choice = read("approve / edit / reject > ")
        if choice is None:
            return {"action": "reject"}
        choice = choice.lower()
        if choice in ("approve", "reject"):
            return {"action": choice}
        if choice == "edit":
            break
        print("Please type approve, edit or reject.")

    changes = {}

    role = read(f"target_role {sorted(ROLES)} (Enter keeps '{profile['target_role']}') > ")
    if role is None:
        return {"action": "reject"}
    if role:
        changes["target_role"] = role.lower()

    level = read(f"experience_level {sorted(LEVELS)} (Enter keeps '{profile['experience_level']}') > ")
    if level is None:
        return {"action": "reject"}
    if level:
        changes["experience_level"] = level.lower()

    skills = read("skills, separated by commas (Enter keeps the current ones) > ")
    if skills is None:
        return {"action": "reject"}
    if skills:
        changes["skills"] = [item.strip() for item in skills.split(",")]

    if not changes:
        print("No changes entered: keeping the profile as proposed.")
        return {"action": "approve"}
    return {"action": "edit", "changes": changes}


def print_profile(profile: dict) -> None:
    print("   target_role:     ", profile["target_role"])
    print("   experience_level:", profile["experience_level"])
    print("   skills:          ", profile["skills"])
    print("   summary:         ", profile["summary"])


def main() -> None:
    file_name = sys.argv[1] if len(sys.argv) > 1 else "sample_cv.txt"

    try:
        cv = load_cv_text(file_name)
    except ValueError as error:
        print("Could not read the CV:", error)
        return

    print(f"Building a profile from {file_name} ...")
    print("(this sends the CV text to Google's Gemini API)")
    try:
        built = build_profile(cv)
    except Exception as error:
        print(f"[error] {type(error).__name__}: {str(error)[:200]}")
        return

    graph = build_graph(InMemorySaver())
    config = {"configurable": {"thread_id": "cli-user"}}
    first = graph.invoke(
        {
            "proposed": built.profile.model_dump(),
            "warnings": built.warnings,
            "needs_review": built.needs_review,
            "decision": "",
            "confirmed_profile": {},
            "log": [],
        },
        config,
    )

    payload = waiting_payload(first)
    if payload is None:
        print("The graph did not pause. Something is wrong.")
        return

    print()
    print(payload["question"])
    print_profile(payload["profile"])
    print("   needs_review:    ", payload["needs_review"])
    print("   warnings:")
    for warning in payload["warnings"] or ["(none)"]:
        print("      -", warning)
    print()

    reply = ask_reply(payload["profile"])
    final = graph.invoke(Command(resume=reply), config)

    print()
    print("Decision:", final["decision"])
    if final["confirmed_profile"]:
        print("Confirmed profile (the only version later steps may use):")
        print_profile(final["confirmed_profile"])
    else:
        print("Nothing was saved.")
    for line in final["log"]:
        print("log:", line)


if __name__ == "__main__":
    main()