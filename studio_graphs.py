from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain_google_genai import ChatGoogleGenerativeAI

from career_context import CareerContext
from prompts import SYSTEM_PROMPT
from profile_tools import get_my_profile, match_my_profile
from tools import find_missing_skills, get_role_skills, search_jobs

# Read the .env file so GOOGLE_API_KEY is available.
load_dotenv()

MODEL_NAME = "gemini-3.5-flash-lite"
model = ChatGoogleGenerativeAI(
    model=MODEL_NAME,
    timeout=60,
    max_retries=3,
)

# The same agent as agent.py, but WITHOUT a checkpointer:
# the Studio server handles memory and threads itself.
career_agent = create_agent(
    model=model,
    tools=[
        get_role_skills,
        find_missing_skills,
        search_jobs,
        get_my_profile,
        match_my_profile,
    ],
    system_prompt=SYSTEM_PROMPT,
    context_schema=CareerContext,
)


# Quick check without Studio: `uv run python studio_graphs.py`
if __name__ == "__main__":
    nodes = list(career_agent.get_graph().nodes)
    print("career_agent nodes:", nodes)
