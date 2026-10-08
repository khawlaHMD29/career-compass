# CareerCompass AI

For the complete implementation map, see
[docs/PROJECT_STRUCTURE.md](docs/PROJECT_STRUCTURE.md). It documents every
application, workflow, configuration, frontend, test, and diagnostic file.

CareerCompass is a small career assistant MVP built around Gemini,
LangChain, and LangGraph. It can turn a CV into a reviewed professional
profile, search jobs from Remotive and Arbeitnow, rank jobs against a confirmed
profile, explain missing skills, and suggest learning priorities.

## Requirements

- Python 3.13+
- `uv`
- A Google Gemini API key in `.env`:

```text
GOOGLE_API_KEY=...
```

Install/synchronise dependencies with:

```powershell
uv sync
```

## Run the application

```powershell
uv run python chat.py
```

## Local web frontend

The MVP also includes a small React/Vite browser frontend backed by a thin
FastAPI adapter. Start the API from the project root:

```powershell
uv run uvicorn api:app --host 127.0.0.1 --port 8000
```

Then, in a second terminal:

```powershell
Set-Location frontend
npm install
npm run dev
```

Open http://127.0.0.1:5173. The API health check is
http://127.0.0.1:8000/health. The browser flow is:

1. Upload a real PDF CV and click **Analyze CV**.
2. Review the Gemini-produced profile and click **Confirm profile**.
3. Search live Remotive and Arbeitnow jobs or click **Match my profile**.
4. Review matching skills, missing skills, skill gaps, and learning direction.

The frontend keeps a generated `thread_id` in memory and sends it as
`X-Thread-ID`; the backend's existing in-memory profile store remains the
source of truth. The current backend profile schema contains role, skills,
experience level, and summary, so the UI does not invent name, education,
work-history, certification, or language fields that the schema cannot
provide.

## Structured agent behavior

Natural-language searches are parsed into a validated `SearchIntent` before
jobs are considered. A `JobSource` boundary preserves provider provenance,
then the search pipeline normalizes listings, rejects stale results, removes
duplicates, and applies hard filters for opportunity type, work mode, location,
role, required skills, and primary keyword evidence. It never silently broadens
a request; an exact search can legitimately return zero results. Exclusion
reasons and source counts are retained internally for evaluation.

The browser chat is a lightweight dynamic supervisor over the existing
capabilities: search messages update thread-scoped intent and results, match
messages run the shared provider and specialist-analysis pipeline, and learning messages use
the small trusted `resources.py` corpus for grounded recommendations. The
thread state keeps a bounded conversation history and preserves intent and
results. No application-submission action exists, so no extra approval
interrupt is needed.

The provider pipeline loads Remotive and Arbeitnow independently, reports a
degraded source without discarding results from the other one, and routes both
search and profile matching through the same freshness and deduplication rules.
A bounded LangGraph workflow fans matching out to fit and requirements
specialists, then applies the existing Python evidence guards. Matching reserves
two model calls against the rate limit before either specialist runs.

`mcp_server.py` exposes deterministic search as one read-only MCP tool. It does
not expose confirmed profiles, thread state, Gemini matching, or write actions;
trusted `CareerContext` is created inside the server rather than accepted as a
tool argument. Run the local stdio server with:

```powershell
uv run python mcp_server.py
```

The CLI supports `/cv <file>`, `/profile`, `/myprofile`, `/forget`,
`/new`, `/thread <name>`, `/threads`, `/state`, and `/tools`. Conversation
messages and confirmed profiles are isolated by `thread_id` and live in RAM
for the lifetime of the process.

Supported CV files are `.txt`, `.md`, and `.pdf` (the first ten PDF pages).
Files are capped at 5 MB and extracted text at 15,000 characters. CV content
and job listings are treated as untrusted data; the model is instructed not
to follow instructions inside them, and Python validates profile fields,
matching facts, result limits, and HTTPS URLs before returning data.

## LangGraph Studio

`langgraph.json` exposes:

- `career_agent` from `studio_graphs.py`
- `skill_gap_workflow` from `workflow.py`
- `skill_gap_workflow_llm` from `workflow_llm.py`

Start Studio with the installed CLI:

```powershell
uv run langgraph dev
```

Studio supplies its own thread/checkpointer handling. The standalone agent
in `agent.py` uses an `InMemorySaver` and always passes
`configurable.thread_id`.

## Checks and tests

The pytest suite installs a collection-time socket guard, and the older
executable checks remain available:

```powershell
uv run python -m compileall -q .
uv run pytest -q
uv run python cv_reader.py
uv run python profile_store.py
uv run python profile_confirm.py
uv run python matching.py
uv run python match_jobs.py test
uv run python security_tests.py
uv run python search_evaluation.py
```

The fixed evaluation is synthetic. A separate live harness collects a
point-in-time snapshot for human labels and refuses to calculate precision while
any result is unreviewed:

```powershell
uv run python live_search_evaluation.py collect
uv run python live_search_evaluation.py review --reviewer "Your name"
uv run python live_search_evaluation.py score
```

`security_tests.py` is network-free unless `--live` is supplied. Live checks
call Gemini repeatedly and should be run sparingly:

```powershell
uv run python security_tests.py --live --runs 1
```

The live harness reports exception types and messages instead of silently
counting failed requests as secure. Gemini and both job feeds remain external
services, so rate limits, model output variance, API availability, and changing
job pools remain operational limitations.
