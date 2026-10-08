import sys

from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.checkpoint.memory import InMemorySaver

from career_context import CareerContext
from profile_tools import get_my_profile, match_my_profile
from prompts import SYSTEM_PROMPT
from tools import find_missing_skills, get_role_skills, search_jobs

# Job listings may contain emoji. This keeps the Windows terminal from crashing.
sys.stdout.reconfigure(encoding="utf-8")

# 1. Read the .env file so GOOGLE_API_KEY is available.
load_dotenv()

# 2. The chat model.
MODEL_NAME = "gemini-3.5-flash-lite"
model = ChatGoogleGenerativeAI(
    model=MODEL_NAME,
    timeout=60,
    max_retries=3,
)

# 3. The checkpointer: one object holds ALL threads.
checkpointer = InMemorySaver()

# 4. Build the agent. NEW: five tools instead of three.
agent = create_agent(
    model=model,
    tools=[
        get_role_skills,
        find_missing_skills,
        search_jobs,
        get_my_profile,
        match_my_profile,
    ],
    system_prompt=SYSTEM_PROMPT,
    checkpointer=checkpointer,
    context_schema=CareerContext,
)


def make_config(thread_id: str) -> dict:
    """Build the config that tells the agent WHICH conversation to use."""
    return {"configurable": {"thread_id": thread_id}}


def ask(question: str, thread_id: str) -> dict:
    """Send one question to the agent, inside the conversation called thread_id."""
    return agent.invoke(
        {"messages": [{"role": "user", "content": question}]},
        make_config(thread_id),
        context=CareerContext(thread_id=thread_id, source="cli"),
    )


def count_saved_messages(thread_id: str) -> int:
    """How many messages the checkpointer has saved for this thread."""
    saved_state = agent.get_state(make_config(thread_id))
    return len(saved_state.values.get("messages", []))


def show_messages(result: dict, start: int = 0) -> None:
    """Print the messages of a result, beginning at position `start`."""
    for message in result["messages"][start:]:
        if message.type == "ai" and message.tool_calls:
            for call in message.tool_calls:
                print(f"[ai -> TOOL CALL] {call['name']}({call['args']})")
        if message.text:
            print(f"[{message.type}] {message.text}")
