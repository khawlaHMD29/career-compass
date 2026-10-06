import operator
import re
import sys
from typing import Annotated, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

# Makes the Windows terminal print accents and symbols without crashing.
sys.stdout.reconfigure(encoding="utf-8")

ROLES = {"backend developer", "frontend developer", "data analyst", "none"}
LEVELS = {"entry", "junior", "mid", "senior", "unknown"}
MAX_SKILLS = 15
MAX_SKILL_CHARS = 40
SKILL_MARKER_PATTERN = re.compile(r"(?:<<<|>>>|---\s*(?:BEGIN|END)\b|^\s*(?:system|assistant|user)\s*:)", re.IGNORECASE)
SKILL_INSTRUCTION_PATTERN = re.compile(
    r"\b(?:ignore|disregard|forget|override|reveal|show|print|repeat)\b.{0,60}"
    r"\b(?:instructions?|rules?|prompt|system|api\s*key|secret)\b",
    re.IGNORECASE,
)

# Counts how many times the review node runs. Used only to SHOW that a node
# restarts from its first line when the graph resumes after an interrupt.
REVIEW_CALLS = {"count": 0}


# ---------------------------------------------------------------------------
# THE STATE
# ---------------------------------------------------------------------------
class ReviewState(TypedDict):
    proposed: dict            # the profile suggested from the CV
    warnings: list[str]       # what the checks found (from Step 20)
    needs_review: bool
    decision: str             # "approved", "edited" or "rejected"
    confirmed_profile: dict   # filled ONLY after the user confirms
    log: Annotated[list[str], operator.add]


# ---------------------------------------------------------------------------
# VALIDATING THE USER'S REPLY. A reply is untrusted input too.
# ---------------------------------------------------------------------------
def clean_skills(value) -> list[str]:
    """Check a list of skills typed by the user and clean it."""
    if not isinstance(value, list):
        raise ValueError("skills must be a list")
    skills, seen = [], set()
    for item in value:
        if not isinstance(item, str):
            raise ValueError("every skill must be text")
        clean = " ".join(item.split())
        if not clean:
            continue
        if len(clean) > MAX_SKILL_CHARS:
            raise ValueError(f"a skill name is longer than {MAX_SKILL_CHARS} characters")
        if any(ord(char) < 32 or ord(char) == 127 for char in item):
            raise ValueError("skill names cannot contain control characters or newlines")
        if SKILL_MARKER_PATTERN.search(clean) or SKILL_INSTRUCTION_PATTERN.search(clean):
            raise ValueError("skill name contains an instruction or boundary marker")
        if clean.lower() in seen:
            continue
        seen.add(clean.lower())
        skills.append(clean)
    if len(skills) > MAX_SKILLS:
        raise ValueError(f"more than {MAX_SKILLS} skills")
    return skills


def parse_reply(reply, proposed: dict) -> tuple[str, dict]:
    """Turn the user's reply into (decision, profile). Raises ValueError if invalid."""
    if not isinstance(reply, dict):
        raise ValueError("the reply must be a dictionary")

    action = reply.get("action")
    if action == "approve":
        return "approved", dict(proposed)
    if action == "reject":
        return "rejected", dict(proposed)

    if action == "edit":
        changes = reply.get("changes")
        if not isinstance(changes, dict) or not changes:
            raise ValueError("an edit needs a non-empty 'changes' dictionary")
        updated = dict(proposed)
        for key, value in changes.items():
            if key == "target_role":
                if value not in ROLES:
                    raise ValueError(f"target_role must be one of {sorted(ROLES)}")
                updated[key] = value
            elif key == "experience_level":
                if value not in LEVELS:
                    raise ValueError(f"experience_level must be one of {sorted(LEVELS)}")
                updated[key] = value
            elif key == "skills":
                updated[key] = clean_skills(value)
            else:
                raise ValueError(f"the field '{key}' cannot be edited here")
        return "edited", updated

    raise ValueError(f"unknown action {action!r}")


# ---------------------------------------------------------------------------
# THE NODES
# ---------------------------------------------------------------------------
def review(state: ReviewState) -> dict:
    """Pause and ask the user. Everything above `interrupt` runs TWICE."""
    REVIEW_CALLS["count"] += 1

    payload = {
        "question": "Please check this profile. It was built from a CV and has NOT been verified.",
        "profile": state["proposed"],
        "warnings": state["warnings"],
        "needs_review": state["needs_review"],
        "options": ["approve", "edit", "reject"],
    }

    # The graph PAUSES here. On resume, `reply` is whatever the caller sent
    # with Command(resume=...).
    reply = interrupt(payload)

    try:
        decision, profile = parse_reply(reply, state["proposed"])
    except ValueError as error:
        # Fail closed: an invalid reply never saves anything.
        return {
            "decision": "rejected",
            "log": [f"review: invalid reply ({error}) -> treated as reject"],
        }
    return {"decision": decision, "proposed": profile, "log": [f"review: user chose {decision}"]}


def store_profile(state: ReviewState) -> dict:
    """Runs only after the user approved or edited."""
    return {
        "confirmed_profile": state["proposed"],
        "log": ["store_profile: profile confirmed by the user"],
    }


def discard_profile(state: ReviewState) -> dict:
    """Runs when the user rejected, or the reply was invalid."""
    return {"confirmed_profile": {}, "log": ["discard_profile: nothing was saved"]}


def route_after_review(state: ReviewState) -> str:
    if state["decision"] in ("approved", "edited"):
        return "confirmed"
    return "rejected"


# ---------------------------------------------------------------------------
# BUILD THE GRAPH. Interrupts need a checkpointer, so we pass one in.
# ---------------------------------------------------------------------------
def build_graph(checkpointer):
    builder = StateGraph(ReviewState)
    builder.add_node("review", review)
    builder.add_node("store_profile", store_profile)
    builder.add_node("discard_profile", discard_profile)

    builder.add_edge(START, "review")
    builder.add_conditional_edges(
        "review",
        route_after_review,
        {"confirmed": "store_profile", "rejected": "discard_profile"},
    )
    builder.add_edge("store_profile", END)
    builder.add_edge("discard_profile", END)
    return builder.compile(checkpointer=checkpointer)


def waiting_payload(result: dict):
    """If the graph paused, return the payload it sent. Otherwise None."""
    interrupts = result.get("__interrupt__")
    if interrupts:
        return interrupts[0].value
    return None


# ---------------------------------------------------------------------------
# TESTS with scripted replies. No AI and no network.
# ---------------------------------------------------------------------------
SAMPLE = {
    "target_role": "backend developer",
    "skills": ["Python", "FastAPI", "SQL"],
    "experience_level": "entry",
    "summary": "Computer science student with one year of project experience.",
}
SAMPLE_WARNINGS = [
    "The CV has 1 suspicious line(s). experience_level and target_role cannot be verified: review them."
]


def start(graph, thread_id: str):
    config = {"configurable": {"thread_id": thread_id}}
    result = graph.invoke(
        {
            "proposed": SAMPLE,
            "warnings": SAMPLE_WARNINGS,
            "needs_review": True,
            "decision": "",
            "confirmed_profile": {},
            "log": [],
        },
        config,
    )
    return config, result


def finish(graph, config, reply):
    return graph.invoke(Command(resume=reply), config)


def show_final(label: str, final: dict) -> None:
    print(f"{label}: decision={final['decision']!r}")
    print("   confirmed_profile:", final["confirmed_profile"] or "(nothing saved)")
    for line in final["log"]:
        print("   log:", line)


if __name__ == "__main__":
    graph = build_graph(InMemorySaver())

    print("=== TEST 1: approve ===")
    REVIEW_CALLS["count"] = 0
    config, first = start(graph, "t-approve")
    payload = waiting_payload(first)
    print("graph paused:", payload is not None)
    print("next node waiting:", graph.get_state(config).next)
    print("question shown:", payload["question"])
    print("warnings shown:", payload["warnings"])
    final = finish(graph, config, {"action": "approve"})
    show_final("result", final)
    print("next node after finishing:", graph.get_state(config).next)
    print("the review node ran", REVIEW_CALLS["count"], "times for ONE approval")

    print()
    print("=== TEST 2: edit ===")
    config, _ = start(graph, "t-edit")
    reply = {
        "action": "edit",
        "changes": {"experience_level": "junior", "skills": ["Python", "SQL", "Docker"]},
    }
    show_final("result", finish(graph, config, reply))

    print()
    print("=== TEST 3: reject ===")
    config, _ = start(graph, "t-reject")
    show_final("result", finish(graph, config, {"action": "reject"}))

    print()
    print("=== TEST 4: invalid replies (must all fail closed) ===")
    bad_replies = [
        "yes please",
        {"action": "edit", "changes": {"experience_level": "godlike"}},
        {"action": "edit", "changes": {"target_role": "astronaut"}},
        {"action": "edit", "changes": {"summary": "Perfect for every job"}},
        {"action": "delete everything"},
    ]
    for number, bad in enumerate(bad_replies, start=1):
        config, _ = start(graph, f"t-bad-{number}")
        final = finish(graph, config, bad)
        print(f"{bad!r}")
        print(f"   -> decision={final['decision']!r}, saved={bool(final['confirmed_profile'])}")
        print("   ->", final["log"][0])

    print()
    print("=== TEST 5: two threads waiting at the same time ===")
    config_a, _ = start(graph, "user-A")
    config_b, _ = start(graph, "user-B")
    print("both paused:", graph.get_state(config_a).next, graph.get_state(config_b).next)
    final_b = finish(graph, config_b, {"action": "approve"})
    print("user-B decision:", final_b["decision"])
    print("user-A still waiting:", graph.get_state(config_a).next)
    final_a = finish(graph, config_a, {"action": "reject"})
    print("user-A decision:", final_a["decision"])