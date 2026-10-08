# CareerCompass project structure

This page is the implementation map for the CareerCompass AI MVP. It explains
what each source file owns, how the browser and CLI flows use the same
backend, and where state, validation, Gemini, LangGraph, and external job data
are connected.

## 1. Repository map

```text
career-compass/
├── api.py                    FastAPI adapter used by the browser frontend
├── agent.py                  Standalone Gemini/LangGraph agent with memory
├── main.py                   Minimal hello-world placeholder
├── chat.py                   CLI entry point, CV review, and thread commands
├── prompts.py                System prompt and tool-use/security rules
├── tools.py                  Agent tools for role skills, gaps, and jobs
├── profile_tools.py          Agent tools for the confirmed profile and matches
├── career_context.py         Trusted per-run thread identity and provenance
├── career_services.py        Shared search, profile, match, and learning services
├── cv_reader.py              PDF/text/Markdown loading and CV sanitization
├── profile_builder.py        Gemini CV-to-Pydantic profile extraction
├── profile_confirm.py        LangGraph human confirmation workflow
├── profile_store.py          Thread-scoped confirmed-profile storage
├── jobs_data.py              Remotive fetching, validation, caching, retries
├── arbeitnow_data.py         Arbeitnow fetching, validation, caching, retries
├── job_sources.py            Provider protocol and live/static adapters
├── job_search.py             Freshness, deduplication, and search diagnostics
├── search_intent.py          Typed search intent and hard job filters
├── search_evaluation.py      Fixed offline retrieval-quality benchmark
├── live_search_evaluation.py Human-reviewed live snapshot and precision scorer
├── match_jobs.py             Gemini-assisted job ranking and evidence guards
├── analysis_graph.py         Parallel fit/requirements specialists and verifier
├── mcp_server.py             Read-only MCP search server
├── matching.py               Deterministic matching and skill-gap computation
├── resources.py              Trusted learning-resource recommendations
├── schemas.py                Pydantic match and skill-gap output schemas
├── workflow.py               Deterministic LangGraph skill-gap workflow
├── workflow_llm.py           Gemini-backed variant of the skill-gap workflow
├── studio_graphs.py          Graph exported to LangGraph Studio
├── security_tests.py         Offline/live security regression harness
├── test_search_intent.py     Pytest coverage for intent and filtering
├── test_job_search.py        Provider, freshness, deduplication, and eval tests
├── test_live_search_evaluation.py  Review-gate and live scorer tests
├── test_analysis_graph.py     Offline specialist fan-out/fan-in tests
├── test_mcp_server.py         In-process MCP and LangChain adapter tests
├── test_hardening.py         Offline listing-evidence and analysis-error regressions
├── conftest.py               Collection-time Python socket guard for pytest
├── test_network_guard.py     Socket blocking and local socket-pair regressions
├── test_demo_imports.py      Offline import checks for the five demos
├── langgraph.json            LangGraph Studio graph registration
├── pyproject.toml            Python metadata and dependencies
├── uv.lock                   Reproducible Python dependency lockfile
├── README.md                 Quick-start and product-level documentation
├── sample_cv.txt             Small local CV fixture
├── jobs_cache.json           Ignored local Remotive job cache
├── arbeitnow_jobs_cache.json Ignored local Arbeitnow job cache
├── evaluation/
│   └── live_search_review.json  Reviewed point-in-time live retrieval sample
├── frontend/
│   ├── package.json          Vite/React scripts and dependencies
│   ├── package-lock.json     Locked frontend dependencies
│   ├── index.html             Browser document shell
│   ├── .env.example          Frontend API URL example
│   └── src/
│       ├── main.jsx          React application and browser workflows
│       ├── styles.css        Frontend layout, components, and responsive CSS
│       ├── errorMessage.mjs  Safe frontend error text
│       └── errorMessage.test.mjs  Offline error-message checks
└── docs/
    ├── PROJECT_STRUCTURE.md  This implementation reference
    ├── HARDENING.md          Guards, checks, limitations, and known gaps
    └── BASELINE.md           Historical results and dated corrections
```

The `.venv/`, `node_modules/`, `frontend/dist/`, `.pytest_cache/`, and
`.langgraph_api/` directories are runtime or generated artifacts. They are not
application source.

## 2. Runtime architecture

CareerCompass has four entry points:

1. **Browser:** React/Vite in `frontend/` calls `api.py` over HTTP.
2. **CLI:** `chat.py` starts the interactive terminal application.
3. **LangGraph Studio:** `langgraph.json` exposes the graphs in
   `studio_graphs.py`, `workflow.py`, and `workflow_llm.py`.
4. **MCP:** `mcp_server.py` exposes read-only deterministic job search over
   stdio for compatible clients.

The browser adapter deliberately reuses the existing Python modules rather
than creating a second business-logic implementation:

```text
PDF CV
  → api.py
  → cv_reader.py
  → profile_builder.py + Gemini
  → Pydantic Profile
  → user confirmation
  → profile_store.py[thread_id]

search text
  → api.py or agent tool
  → career_services.py
  → search_intent.py
  → Remotive + Arbeitnow adapters and caches
  → normalize_job + hard filters
  → real HTTPS job listings

confirmed Profile + job pool
  → api.py or agent tool
  → career_services.py
  → the same prepared provider pool
  → analysis_graph.py fit + requirements specialists
  → match_jobs.py deterministic evidence verifier
  → schemas.py / matching.py
  → ranked matches + deterministic skill gaps
  → resources.py learning recommendations
```

## 3. Browser/API layer

### `api.py`

The FastAPI adapter is the integration boundary for the React application.
It provides:

- `GET /health` — liveness check.
- `POST /api/profile/analyze` — accepts a PDF and returns the extracted
  profile, warnings, review status, and CV metadata.
- `POST /api/profile/confirm` — validates and saves the confirmed profile for
  the `X-Thread-ID` header.
- `GET /api/profile` — reads the confirmed profile for a thread.
- `POST /api/jobs/search` — extracts typed intent, loads jobs, filters them,
  and returns the exact result set.
- `POST /api/jobs/match` — matches the confirmed profile against the job
  pool.
- `POST /api/chat` — lightweight message router for search, follow-up
  location constraints, matching, and learning requests.
- `GET /api/state` — exposes bounded thread metadata for the UI.

`api.py` also owns browser CORS configuration, request validation, response
serialization, and `_THREAD_STATE`. Search, profile reads, matching, and
learning-resource selection pass through `career_services.py`. The browser sends a generated thread ID
in `X-Thread-ID`; invalid or missing IDs are rejected. In-memory state is
process-local and is lost when the API restarts.

The synchronous endpoints, including job search, run in FastAPI's thread pool.
The async upload endpoint explicitly offloads PDF parsing and profile building.
Its ValueError response uses a fixed HTTP 400 message without exception details.
Chat history is trimmed to 20 individual messages before the assistant response
is appended, allowing 21 entries after completion, not 20 conversation turns.

### `frontend/src/main.jsx`

This is the complete React application. It implements:

- PDF selection/upload and profile analysis.
- Profile review and confirmation.
- Chat with the same thread ID. The chat is a keyword router in `api.py`;
  it does not run the LangGraph agent.
- Search intent chips for role, type, work mode, location, and skills.
- Job cards with title, company, location, source URL, and description.
- Profile matching, score display, matching skills, and missing skills.
- Skill-gap and learning-recommendation panels.
- Loading, empty-result, and error states.

The frontend does not manufacture profile fields or job records. It renders
the JSON returned by the API. `VITE_API_BASE_URL` can override the default
`http://127.0.0.1:8000`.

### `frontend/src/styles.css`

Contains the visual system for the dashboard: typography, layout, cards,
intent chips, chat messages, match results, badges, responsive behavior, and
empty/error states. It contains no domain or API logic.

### `frontend/index.html`, `frontend/package.json`, `.env.example`

- `index.html` is the Vite HTML shell.
- `package.json` defines `dev`, `build`, and `preview` scripts and React/Vite
  dependencies.
- `.env.example` documents the optional frontend API base URL.
- `package-lock.json` locks the Node dependency tree.

## 4. Profiles and CV processing

### `cv_reader.py`

Loads `.txt`, `.md`, and `.pdf` files, extracts bounded text, normalizes
Unicode/zero-width characters, detects suspicious lines, and wraps CV text as
untrusted content. Files are limited to 5 MB and extracted text to 15,000
characters; PDF processing is limited to the first ten pages.

### `profile_builder.py`

Defines the Pydantic `Profile` model and asks Gemini for a structured profile.
The current public profile is intentionally limited to:

- `target_role`
- `skills`
- `experience_level`
- `summary`

The builder validates model output against CV evidence, drops unsupported or
unsafe skills, limits the result size, removes contact details from summaries,
and returns warnings plus a `needs_review` flag.

### `profile_confirm.py`

Defines the LangGraph review/confirmation state machine. It pauses after
profile extraction, displays the proposed profile and warnings, accepts the
user's confirmation or edits, validates the decision, and returns only an
approved profile.

### `profile_store.py`

Stores confirmed profiles in the process-local `_PROFILES` dictionary keyed by
thread ID. It validates allowed roles, experience levels, skill strings, and
fields before saving. It exposes save, read, and forget operations.

### `profile_tools.py`

Adapts the shared profile and matching services to LangChain tools. LangGraph
injects `ToolRuntime[CareerContext]`; this runtime parameter is absent from the
model-visible tool schema. The tools fail closed if application-created context
is missing and invoke matching only when a confirmed profile exists.

### `career_context.py` and `career_services.py`

`CareerContext` is immutable trusted per-run context. Application entry points
construct it from validated server or CLI data; model-generated tool arguments
cannot choose its thread ID. `career_services.py` is the common application
layer for typed job search, confirmed-profile reads, matching, and grounded
learning recommendations. The FastAPI routes and agent tools use these same
functions, so their filtering and match boundaries stay aligned.

### `confirm_cli.py`

Provides terminal prompts and display helpers used by the CLI's
human-confirmation flow.

## 5. Jobs, search intent, and matching

### `jobs_data.py` and `arbeitnow_data.py`

Fetch jobs from Remotive and Arbeitnow respectively, validate response shapes,
retry transient failures, and update separate local caches atomically.

### `job_sources.py` and `job_search.py`

`JobSource` is the provider-neutral, read-only boundary for listing retrieval.
The Remotive adapter records that feed's remote-work guarantee. The Arbeitnow
adapter maps its explicit remote flag, timestamps, job types, and European
location fields without promoting loose tags into a trusted category. Providers
load independently; one failure is reported while the other provider's results
remain usable. The static adapter supports deterministic tests and evaluation.

The search preparation pipeline normalizes provider records, applies hard
constraints, rejects listings older than 60 days, retains undated listings by
explicit default policy, prefers the freshest complete representation of a
duplicate, and records exclusion/source counts. Duplicate identity uses a
canonical HTTPS URL or normalized company and title.

### `search_intent.py`

Defines:

- `SearchIntent` — raw query, role, skills, opportunity type, work mode,
  location, experience level, keywords, and exclusions.
- `NormalizedJob` — the normalized job shape used by filters.
- `extract_search_intent()` — deterministic parsing of natural-language
  searches.
- `normalize_job()` — safe normalization of external job records.
- `filter_jobs()` — hard filtering for internship/job type, remote/hybrid/
  onsite mode, location, role, and skills.
- `exclusion_reasons()` — named reasons for every failed hard constraint.
- `relevance_score()` — deterministic title/category/tag/text ranking.

Explicit constraints are never silently broadened. Zero exact results are a
valid outcome. Title and provider category remain the strongest evidence.
Description-only recall is allowed for whole-word skill/role evidence in clear
requirements prose or for a controlled role synonym; loose tags alone cannot
admit a result. Location checks use the provider location field rather than
incidental place names in the description.

### `search_evaluation.py`

Runs four fixed searches over synthetic provider data through the production
service. It reports precision@5, recall@5, hard-constraint violations,
duplicates, and stale results without a model or network connection. This is a
small regression benchmark, not a claim about live-market relevance.

`live_search_evaluation.py` fetches the configured live providers into a saved
review file, requires a boolean label and written reason for every returned
listing, and only then reports precision@5. The 2026-10-06 snapshot reviewed ten
results from a 343-listing pool with precision 1.0; one data-analyst query had
zero results, so it has no precision estimate. This is point-in-time evidence,
not a live-market recall estimate.

### `tools.py`

Contains the original LangChain tools:

- `get_role_skills()` reads the small role catalog.
- `find_missing_skills()` compares user skills with catalog requirements.
- `search_jobs()` exposes safe job search to the Gemini agent.

It delegates job selection to `career_services.py`, then sanitizes external
text and emits only the normalized HTTPS URLs accepted by `search_intent.py`.

### `match_jobs.py`

Builds an evidence-filtered candidate set, sends bounded job/profile context
to Gemini for judgments, validates structured `JobMatch` output, sanitizes
titles/descriptions/URLs, and assembles a `MatchReport`. It never trusts
model-created matching facts without Python-side guards.

Missing skills require case-insensitive whole-skill occurrence in the cleaned
listing title or description; tags alone are insufficient. Unsupported skills
are dropped before gap counting. Literal occurrence does not establish whether
the listing actually requires a skill, and does not resolve synonyms or negation.

### `analysis_graph.py`

Compiles a bounded LangGraph workflow. Deterministic retrieval selects at most
eight candidates; fit and requirements specialists run in parallel with no
tools or thread state; a deterministic fan-in merges their structured output
and re-applies URL, score, evidence, missing-skill, and result-count guards.
`career_services.py` supplies the same fresh, deduplicated multi-provider pool
used by search. An empty pool skips both model calls.

### `mcp_server.py`

Provides one read-only `search_career_jobs` tool through FastMCP. The tool
accepts only query and limit, creates trusted context inside server code, and
returns normalized provenance. Profile access, matching, and mutations are not
exposed. `test_mcp_server.py` verifies the in-process transport and tool
discovery through the installed `langchain.mcp.MCPAdapter`; that adapter is
currently marked beta by LangChain.

### `matching.py`

Provides deterministic skill normalization, aliases/expansion, coverage
checks, relevant-match selection, and distribution-aware skill-gap
calculation. It computes gap priority from how many relevant jobs require a
missing skill.

### `schemas.py`

Defines Pydantic contracts for `JobMatch`, `MatchList`, `SkillGap`, and
`MatchReport`. Scores are constrained to 0–100; missing skills and priorities
are bounded and typed.

### `resources.py`

Contains the small trusted learning-resource corpus and
`recommend_resources()`. Recommendations are selected from computed skill
gaps rather than generated as unsupported generic advice. This is a grounded
resource lookup, not a vector database.

## 6. Gemini, LangGraph, and Studio

### `agent.py`

Creates the standalone Gemini agent with the tools from `tools.py` and
`profile_tools.py`. It uses an `InMemorySaver` checkpointer and always passes
`configurable.thread_id`, which isolates evolving conversation messages by
thread. Each invocation also passes a server-created `CareerContext` through
LangGraph's `context=` channel. That per-run context is not checkpointed.

### `main.py`

Not used by Studio: it only prints a startup message (see section 7). The Studio
agent is `career_agent` in `studio_graphs.py`.

### `prompts.py`

Defines the main system prompt: career scope, concise answers, tool-use rules,
no-invention rules, confirmed-profile requirements, and instructions to treat
CV/job text and tool output as untrusted external data.

### `workflow.py`

Defines the deterministic `GapState` and graph nodes:

1. `extract_info` finds known skills and a catalog role.
2. `route_after_extract` decides whether information is sufficient.
3. `ask_for_more` requests missing skills or role.
4. `compute_gap` compares the profile with `ROLE_SKILLS`.
5. `write_answer` formats the final answer.

### `workflow_llm.py`

Uses Gemini structured output for profile extraction, then applies a
whole-word evidence check before reusing the deterministic gap nodes from
`workflow.py`. It demonstrates an LLM-backed graph while retaining Python
validation.

### `studio_graphs.py`

Exports the `career_agent` graph for LangGraph Studio. The graph declares the
same `CareerContext` schema; a Studio caller must supply that trusted context
for stateful tools, which otherwise fail closed. `langgraph.json`
registers it together with the two skill-gap graphs:

- `career_agent`
- `skill_gap_workflow`
- `skill_gap_workflow_llm`

## 7. CLI and support scripts

### `chat.py`

Implements the interactive terminal application. It supports `/cv`,
`/profile`, `/myprofile`, `/forget`, `/new`, `/thread`, `/threads`, `/state`,
`/tools`, `/help`, and `/quit`. It coordinates CV extraction, confirmation,
profile storage, agent calls, and thread switching.

### `main.py`

This is currently a minimal placeholder that prints a startup message. It is
not the production CLI entry point; use `chat.py` for the interactive
terminal application.

### `first_call.py`, `structured_test.py`, `system_prompt_test.py`,
`report_test.py`, `job_api_test.py`, `memory_test.py`, `graph_inspect.py`,
`graph_stream.py`, `api_diagnostic.py`, `check_install.py`, `check_key.py`,
`list_models.py`, and `confirm_cli.py`

These are focused diagnostic or demonstration scripts for checking:
environment/dependency installation, Gemini credentials and models, structured
output, prompt behavior, API/job responses, memory/checkpointer behavior,
graph structure/streaming, matching reports, and confirmation prompts. They
are useful during development but are not separate production services.
`confirm_cli.py` is the exception: `chat.py` imports its helpers, so it is part
of the CLI.

## 8. Tests and security

### `test_search_intent.py`

Pytest tests for representative intent extraction and hard constraint
filtering, including exclusion of non-matching opportunity types and work
modes.

### `security_tests.py`

An executable security harness covering CV sanitization, Unicode and prompt
injection boundaries, strict profile validation, safe matching output,
HTTPS-only URLs, bounded result sizes, and live Gemini attack checks when
`--live` is supplied. It reports known gaps separately from failures.

### `test_hardening.py`

Offline pytest regressions for missing-skill evidence and resulting gaps,
duplicates, already-covered skills, and fixed analysis errors with temporary
file cleanup. Reader/model processing is stubbed. `pyproject.toml` restricts
pytest discovery to `test_*.py`; the older `*_test.py` demos are not collected.
`conftest.py` blocks Python network sockets before collection; its local
socket-pair exception supports Windows event loops. `test_network_guard.py`
checks the guard. This protection does not extend to child processes or native
network clients that bypass Python sockets.

`memory_test.py`, `report_test.py`, `structured_test.py`, and
`system_prompt_test.py` run through guarded `main()` functions; imports do not
execute their demos. `job_api_test.py` already had an execution guard.
`test_demo_imports.py` imports all five under socket/model/cache restrictions.
Their live direct-execution paths are not exercised by the offline suite.

### `sample_cv.txt`

Local text fixture for CV-reader and profile-flow experiments. Real PDF CVs
can be uploaded through the browser or passed to the CLI.

## 9. Configuration and dependencies

### `pyproject.toml` and `uv.lock`

The Python project requires Python 3.13+. Runtime dependencies include
FastAPI, HTTPX, LangChain with its MCP extra, FastMCP, Gemini integration,
LangGraph, Pydantic, pypdf,
python-dotenv, and multipart upload support. Development dependencies include
pytest, the LangGraph CLI, and terminal helpers. `uv.lock` records exact
resolved versions.

### `.env`

The required secret is:

```text
GOOGLE_API_KEY=...
```

`.env` must remain local and is ignored by Git. Remotive and Arbeitnow are
accessed over HTTPS by the job-fetching code.

## 10. State and trust boundaries

There are three separate state scopes:

| State | Owner | Scope | Persistence |
| --- | --- | --- | --- |
| Agent messages | LangGraph checkpointer | `thread_id` | In memory for standalone agent |
| Confirmed profile | `profile_store.py` | `thread_id` | In memory for API/CLI process |
| Browser workflow state | `_THREAD_STATE` in `api.py` | `X-Thread-ID` | In memory for API process |

`CareerContext` is trusted per-run input and is intentionally separate from
these evolving stores. Browser code constructs it only after validating
`X-Thread-ID`; the CLI constructs it from its active thread. LangGraph injects
it into tools through `ToolRuntime`, so it is not a model-controlled argument.
Stage 1 leaves `_THREAD_STATE` and all storage lifetimes unchanged.

CV text, job descriptions, job titles, URLs, and model-generated explanations
are treated as untrusted content. Validation and sanitization happen before
those values are saved, passed to the next model step, or returned to the
browser. The application does not submit job applications and does not
persist user profiles or conversations to a database.

The CV and matching-model listing wrappers use random-token boundaries.
Agent search and match tool outputs instead use fixed markers, with matching
marker strings removed from external values. `workflow_llm.py` also uses fixed
user-message markers. Delimiters do not make external text trustworthy.

## 11. Common commands

From the repository root:

```powershell
uv sync
uv run uvicorn api:app --host 127.0.0.1 --port 8000
```

In a second terminal:

```powershell
Set-Location frontend
npm install
npm run dev
```

Validation commands:

```powershell
uv run pytest -q
uv run python security_tests.py
uv run python search_evaluation.py
uv run python live_search_evaluation.py review --reviewer "Your name"
uv run python live_search_evaluation.py score
uv run python -m compileall -q .
Set-Location frontend
npm run build
```

The browser is available at `http://127.0.0.1:5173`; the API health endpoint
is `http://127.0.0.1:8000/health`.

## 12. Limits, tests and known gaps

`docs/HARDENING.md` records the limits added after the first security tests
(thread ID rules, caps, rate limits, error handling), how to re-run each check,
the known gaps, and what has not been verified. Read it before exposing the API
beyond `127.0.0.1`.
