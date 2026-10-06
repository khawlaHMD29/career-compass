import operator
import re
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph

from matching import expand_skills, skill_is_covered
from tools import ROLE_SKILLS

# ---------------------------------------------------------------------------
# 1. THE STATE: every field the graph carries from node to node.
# ---------------------------------------------------------------------------


class GapState(TypedDict):
    user_text: str        # what the user wrote (the input)
    skills: list[str]     # skills found in the text
    role: str             # target role found in the text ("" if none)
    matching: list[str]   # catalog skills the user covers
    missing: list[str]    # catalog skills the user does not cover
    answer: str           # the final text for the user
    # The `Annotated[..., operator.add]` part is a REDUCER: when a node returns
    # {"log": ["x"]}, it is ADDED to the existing list instead of replacing it.
    log: Annotated[list[str], operator.add]


# ---------------------------------------------------------------------------
# 2. SMALL HELPERS used by the nodes.
# ---------------------------------------------------------------------------

# Skills we know how to spot in a sentence (lowercase -> display name).
KNOWN_SKILLS = {
    "python": "Python",
    "fastapi": "FastAPI",
    "django": "Django",
    "flask": "Flask",
    "sql": "SQL",
    "postgresql": "PostgreSQL",
    "mysql": "MySQL",
    "git": "Git",
    "docker": "Docker",
    "excel": "Excel",
    "pandas": "pandas",
    "javascript": "JavaScript",
    "react": "React",
    "html": "HTML",
    "css": "CSS",
}

# Words that point to a role in our catalog.
ROLE_KEYWORDS = {
    "backend": "backend developer",
    "frontend": "frontend developer",
    "data analyst": "data analyst",
}


def find_skills(text: str) -> list[str]:
    """Find known skills as WHOLE words, so 'sql' is not found inside 'postgresql'."""
    lowered = text.lower()
    found = []
    for key, display in KNOWN_SKILLS.items():
        if re.search(rf"(?<![a-z0-9]){re.escape(key)}(?![a-z0-9])", lowered):
            found.append(display)
    return found


def find_role(text: str) -> str:
    """Return the catalog role mentioned in the text, or '' if none."""
    lowered = text.lower()
    for keyword, role in ROLE_KEYWORDS.items():
        if keyword in lowered:
            return role
    return ""


# ---------------------------------------------------------------------------
# 3. THE NODES: plain functions. Each returns ONLY the fields it changes.
# ---------------------------------------------------------------------------


def extract_info(state: GapState) -> dict:
    """Node 1: read the user's text and fill in skills and role."""
    skills = find_skills(state["user_text"])
    role = find_role(state["user_text"])
    return {
        "skills": skills,
        "role": role,
        "log": [f"extract_info: skills={skills}, role={role!r}"],
    }


def ask_for_more(state: GapState) -> dict:
    """Node 2a: something is missing, so ask for it."""
    questions = []
    if not state["skills"]:
        questions.append("Which skills do you have?")
    if not state["role"]:
        questions.append("Which role are you aiming for (backend, frontend or data analyst)?")
    return {
        "answer": "I need a bit more information. " + " ".join(questions),
        "log": ["ask_for_more: asked the user for the missing information"],
    }


def compute_gap(state: GapState) -> dict:
    """Node 2b: compare the user's skills with the catalog skills for the role."""
    have = expand_skills(state["skills"])
    matching = []
    missing = []
    for skill in ROLE_SKILLS[state["role"]]:
        if skill_is_covered(skill, have):
            matching.append(skill)
        else:
            missing.append(skill)
    return {
        "matching": matching,
        "missing": missing,
        "log": [f"compute_gap: {len(matching)} covered, {len(missing)} missing"],
    }


def write_answer(state: GapState) -> dict:
    """Node 3: turn the computed gap into a sentence."""
    if state["missing"]:
        text = (
            f"For {state['role']}, you already cover: {', '.join(state['matching']) or 'nothing yet'}. "
            f"You still need: {', '.join(state['missing'])}."
        )
    else:
        text = f"You already cover every catalog skill for {state['role']}."
    return {"answer": text, "log": ["write_answer: wrote the final answer"]}


# ---------------------------------------------------------------------------
# 4. THE ROUTING FUNCTION for the conditional edge.
# ---------------------------------------------------------------------------


def route_after_extract(state: GapState) -> str:
    """Look at the state and return a LABEL. The map below turns it into a node."""
    if state["skills"] and state["role"]:
        return "ready"
    return "need_more"


# ---------------------------------------------------------------------------
# 5. BUILD THE GRAPH: add nodes, connect them, compile.
# ---------------------------------------------------------------------------

builder = StateGraph(GapState)

builder.add_node("extract_info", extract_info)
builder.add_node("ask_for_more", ask_for_more)
builder.add_node("compute_gap", compute_gap)
builder.add_node("write_answer", write_answer)

builder.add_edge(START, "extract_info")
builder.add_conditional_edges(
    "extract_info",
    route_after_extract,
    {"ready": "compute_gap", "need_more": "ask_for_more"},
)
builder.add_edge("compute_gap", "write_answer")
builder.add_edge("write_answer", END)
builder.add_edge("ask_for_more", END)

graph = builder.compile()


def run(user_text: str) -> dict:
    """Run the graph once. The input only needs user_text and an empty log."""
    return graph.invoke({"user_text": user_text, "log": []})


# ---------------------------------------------------------------------------
# 6. TESTS (no AI, no network).
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("=== STRUCTURE ===")
    drawable = graph.get_graph()
    for edge in drawable.edges:
        kind = "conditional" if edge.conditional else "always"
        print(f" {edge.source} -> {edge.target}   [{kind}]")

    tests = [
        "I know Python, FastAPI and SQL. I want to become a backend developer.",
        "I want to become a backend developer.",
        "I know Python and SQL.",
        "I know Excel and SQL. I want to be a data analyst.",
    ]
    for number, text in enumerate(tests, start=1):
        print()
        print(f"=== TEST {number}: {text}")
        final_state = run(text)
        print("Answer:", final_state["answer"])
        print("Log:")
        for line in final_state["log"]:
            print("   -", line)

    print()
    print("=== WATCH TEST 1 STEP BY STEP (stream) ===")
    for chunk in graph.stream(
        {"user_text": tests[0], "log": []}, stream_mode="updates"
    ):
        for node_name, update in chunk.items():
            print(f"node '{node_name}' returned the fields: {list(update.keys())}")