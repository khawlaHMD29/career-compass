# Hardening and test record

This file records the limits and checks added to CareerCompass after the first
security tests. It lists what each check showed when it was run, and what is
still open. It is not a guarantee of safety.

## Limits in the API (api.py, profile_store.py)

- Thread IDs must be 32 to 120 characters from letters, digits and . _ : -
  The thread ID is the only secret protecting a profile.
- /api/state and /api/profile do not create server-side entries.
- The chat registry keeps at most 500 threads and drops the oldest.
- Chat history is trimmed to 20 message entries after the user message, then
  the assistant response is appended: a completed request can leave 21 entries.
  These are individual messages, not 20 user/assistant turns.
- The confirmed-profile store keeps at most 500 profiles and drops the oldest.
  A stored profile has only role, level and skills. The free-text summary is dropped.
- Uploads must be PDFs of at most 5 MB. The temporary file is deleted in a
  finally block. The slow work runs in a thread pool, so the server stays
  responsive during a model call.
- Calls that use Gemini (/api/profile/analyze, /api/jobs/match, and the match
  branch of /api/chat) are limited to 6 per thread and 30 in total per 60
  seconds, then answer HTTP 429 with a Retry-After header.
  The constants are MODEL_CALLS_PER_THREAD, MODEL_CALLS_GLOBAL and
  MODEL_WINDOW_SECONDS. Their values are guesses.
- Matching reserves two units before its fit and requirements specialists run;
  profile analysis reserves one. A refused reservation starts no model call.
- Model and job service failures return generic 502 and 503 messages that do
  not include the exception text.
- ValueError during /api/profile/analyze returns HTTP 400 with a fixed message,
  never the original exception text. Temporary-file cleanup still runs.
- route_message decides which branch of /api/chat handles a message.
  "Which jobs fit my profile?" goes to matching, not to search.

## Listing evidence and boundaries

- Missing skills must occur as whole skill names, case-insensitively, in the
  HTML-cleaned listing title or description. Tags alone do not count. Skills
  already covered by the profile are removed, as are duplicates; at most six
  remain. Unsupported skills cannot contribute to computed skill gaps.
- This is a literal occurrence check, not proof that a skill is required.
  Negated or malicious claims can still pass; synonyms can be missed.
- CV extraction and the matching model's listing input use random-token
  boundaries. Agent search and match tool outputs use fixed markers and remove
  matching marker strings from external text. They do not use random tokens.
  The separate workflow_llm.py demo uses fixed user-message markers as well.

## Frontend (frontend/src)

- The thread ID is 32 random hexadecimal characters from crypto.getRandomValues.
- Job and match links go through safeHref, which allows only https URLs.
- An error boundary replaces a crashed page with a message and a Reload button.
- errorMessage.mjs turns server errors into text. A FastAPI validation error
  (a list) is never shown as [object Object]. A request that fails to reach the
  server shows a fixed message instead of the browser's own text.
- JobCard shows skills when a job has no tags, and hides a missing salary.

## How to re-run the checks

- uv run python security_tests.py (last result: 24 pass, 0 fail, 5 known gaps)
- uv run python api_probe4.py and uv run python api_probe8.py
- uv run python api_probe7.py (its search branch installs in-memory empty job
  fixtures, so the probe cannot fetch either live provider)
- uv run python profile_store.py
- uv run python match_jobs.py test
- uv run python search_evaluation.py
- uv run python live_search_evaluation.py review --reviewer "Your name"
- uv run python live_search_evaluation.py score
- uv run pytest -q (last result: 56 passed; pyproject.toml restricts discovery to test_*.py)
- node frontend/src/errorMessage.test.mjs
- npm --prefix frontend run build

Add --live to security_tests.py to call Gemini. Each attack is repeated, but a
result such as "0 of 3" is weak evidence, not proof.

test_hardening.py covers listing evidence, tag-only and substring rejection,
deduplication, already-covered skills, skill-gap propagation, and fixed analysis
errors with temporary-file cleanup using fake reader/model functions. It does
not call Gemini or either job provider. The *_test.py demos are excluded from pytest;
the four Gemini demos now place execution inside guarded main() functions.
test_demo_imports.py imports these four plus job_api_test.py with model
construction/invocation and job-cache reads forbidden, under the socket guard.
Executing a demo directly still intentionally runs its live workflow.

conftest.py installs a Python socket audit guard before project test collection,
including import-time execution. It rejects IPv4/IPv6 network socket creation,
connections/datagrams, and DNS. Local socket pairs are allowed for Windows
asyncio/TestClient. test_network_guard.py verifies blocking during collection
and tests, plus local socket-pair operation. This is not an OS firewall and does
not cover subprocesses or native clients bypassing Python sockets. Standalone
scripts only receive this guard when explicitly importing conftest first.

The grounding boundary check uses ASCII letter/digit lookarounds; it rejects
SQL within PostgreSQL and Docker within Dockerized, but is not a complete
Unicode-aware tokenizer.

The search policy keeps provider identity outside untrusted payload
fields, canonicalizes only HTTPS URLs for deduplication, and records every hard
constraint, freshness, and duplicate exclusion. Undated jobs are retained by
default because absence of a provider date is not proof that a listing is old.
The fixed evaluation uses synthetic data. The separate live snapshot requires
human labels before it calculates precision. On 2026-10-06 both providers
loaded 343 records; 10 returned results were reviewed and all 10 were relevant.
The data-analyst query returned no result, and the snapshot does not estimate
recall or future-market behavior.

The MCP surface is read-only and exposes deterministic search only. In-process
tests verify FastMCP execution and LangChain MCP discovery with network sockets
blocked. The installed `langchain.mcp` API reports itself as beta.

## Known gaps (still open)

- The tripwire misses look-alike letters, rephrased attacks and non-English attacks.
- A convincing written claim in a CV can still reach the profile. Human
  confirmation is the real defense.
- The per-thread rate limit is bypassed by inventing new thread IDs. The global
  limit bounds the cost, and one noisy client can use it up for everyone.
- Failed model calls count toward the rate limit.
- The upload is read into memory before the rate limit is checked.
- /api/jobs/search is not rate limited. It is a synchronous endpoint, so FastAPI
  runs it in a thread pool, off the event loop. Thread-pool capacity is finite.
- Rate limits and caps live in memory, per process, and reset on restart.
  A profile dropped by the cap simply disappears.
- The thread ID works like a password: there is no login.
- /docs is open, which is fine locally and not for a real deployment.
- Message routing uses keywords, and only a small set of sentences is tested.
- "Which of these jobs matches me?" matches against the whole job pool, not the
  jobs the user just searched.
- A failed request clears the text the user typed in the chat box.
- The "could not reach the server" message is also shown for other fetch
  failures, such as a request blocked by CORS.
- The CV text is sent to Google's Gemini API.

## Not verified

- The error boundary has never been triggered.
- The browser flow was not reported after the latest changes.
- The network-failure message has not been seen in a browser.
- The match branch of /api/chat has not run against the real model.
- The new two-specialist matching graph has been exercised with deterministic
  fake specialists only; no live Gemini matching call was made for this change.
