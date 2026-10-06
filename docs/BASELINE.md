# Baseline record

Recorded 2026-10-05 12:10. This describes what was tested on that day. It is not a safety guarantee.

## Environment

- uv: uv 0.12.19 (bea138450 2026-09-24 x86_64-pc-windows-msvc)
- python (project): Python 3.13.15
- node: v24.16.0
- npm: 11.13.0
- git: git version 2.45.1.windows.1
- Repository status verified 2026-10-06: the project root is career-compass/.
  It has no first commit and no remote; this project is not on GitHub.

## Historical checks (originally described as offline; qualification below)

| Check | Exit code | Result | Last output line |
| --- | --- | --- | --- |
| security_tests.py | 0 | PASS | CAUGHT: 0 |
| api_probe4.py | 0 | PASS | ALL API CHECKS PASSED |
| api_probe7.py | 0 | PASS | ALL API CHECKS PASSED |
| api_probe8.py | 0 | PASS | ALL ROUTING CHECKS PASSED |
| profile_store.py | 0 | PASS | ALL PROFILE STORE CHECKS PASSED |
| match_jobs.py test | 0 | PASS | ALL OFFLINE CHECKS PASSED |
| pytest | 0 | PASS | 2 passed in 19.06s |
| errorMessage test (node) | 0 | PASS | ALL ERROR MESSAGE CHECKS PASSED |
| frontend build | 0 | PASS | [32m✓ built in 1.56s[39m |

The original record reports all commands passing. It does not establish that
the run made no external calls: api_probe7.py can fetch Remotive, and default
pytest discovery included *_test.py demos that call Gemini on import. Preserve
these historical results without treating them as verified offline execution.

## Offline procedure correction (2026-10-06)

pyproject.toml now restricts pytest discovery to test_*.py. After the owner's
change, plain `uv run pytest -q` was independently rerun: exit 0, 2 passed in
0.05s, before the new hardening tests were added. At that time, the four unguarded Gemini demos
are memory_test.py, report_test.py, structured_test.py, and system_prompt_test.py.
job_api_test.py already guards its executable demonstration with __main__.

For an offline API probe, use:

```powershell
uv run python -c "import api, runpy; api.load_jobs = lambda: []; runpy.run_path('api_probe7.py', run_name='__main__')"
```

This replaces only job loading in that test process with an empty fixture. It
does not verify live Remotive fetching. See HARDENING.md for the current checks.

## Hardening verification (2026-10-06)

After grounding missing skills in listing titles/descriptions and replacing
analysis ValueError details with fixed text, these commands all exited 0:

- `uv run python security_tests.py`: 24 PASS, 0 FAIL, 5 GAP. The corrupt-PDF
  fixture also printed `EOF marker not found`; its rejection check passed.
- `uv run python api_probe4.py`: ALL API CHECKS PASSED.
- The offline api_probe7.py wrapper above: ALL API CHECKS PASSED.
- `uv run python api_probe8.py`: ALL ROUTING CHECKS PASSED.
- `uv run python profile_store.py`: ALL PROFILE STORE CHECKS PASSED.
- `uv run python match_jobs.py test`: ALL OFFLINE CHECKS PASSED; the example
  retains Docker from the description and drops unsupported Kubernetes.
- `uv run pytest -q`: 10 passed in 7.13s, including eight new regression cases.
- `node frontend\src\errorMessage.test.mjs`: ALL ERROR MESSAGE CHECKS PASSED.
- `npm --prefix frontend run build`: 24 modules transformed; built in 9.40s.

Windows sandbox interpreter access initially failed with Access denied; the
approved pytest retry succeeded. Regression commands used approved execution
outside that sandbox where needed. No live Gemini or Remotive calls were made.
The checks do not establish browser end-to-end behavior or model reliability.

## Socket guard and installed API verification (2026-10-06)

- Before adding the guard, `uv run pytest -q --durations=10` reported 10 passed
  in 1.64s. The first matcher/API fixture setups took 0.75s/0.77s. The earlier
  7.13s run ran alongside other checks; contention is a plausible explanation,
  not a measured attribution for the entire difference.
- With the collection-time socket guard and extra grounding/network tests,
  the same command reported 21 passed in 2.84s; the first matcher/API setups
  took 1.16s/1.41s. No live network access was needed.
- An in-memory mutation check separately raised MAX_MISSING to 100 and
  MAX_EXPLANATION to 10000. Security check C1 failed for each mutation, as
  expected. Original constants were restored; no source file was modified.
- The six Python script checks above were rerun via `uv run python -c` with
  `import conftest` followed by `runpy.run_path(..., run_name='__main__')`.
  match_jobs.py received the `test` argument; api_probe7.py used the empty job
  fixture. They passed, including 24 PASS / 0 FAIL / 5 GAP for security.
- The Node error-message check passed and the frontend build completed in
  3.02s (24 modules). The Python socket guard does not cover those Node commands.
- Installed versions inspected: langchain 1.4.3, langgraph 1.2.12,
  langchain-core 1.6.6, langgraph-checkpoint 4.2.0.
- A socket-blocked, model-free stdin smoke test verified StateGraph's
  context_schema, invoke(..., context=...), Runtime.context, InMemorySaver
  thread isolation and continued state, and absence of context from saved
  state values. It also verified ToolRuntime is hidden from the model-visible
  tool schema and ToolNode injects the server context even if a tool-call
  argument tries to supply a forged runtime. create_agent's context_schema,
  state_schema, and checkpointer parameters were verified by signature inspection.
- This was an isolated API probe, not a Stage 1 implementation. The application
  still must construct context itself and align its thread ID with checkpoint
  configuration. No persistent database, real-model graph flow, or Studio
  context integration was tested.

## Demo import verification (2026-10-06)

The four Gemini demos now execute only through guarded main() functions.
Their original executable bodies were compared as Python syntax trees before
and after wrapping, including string values. The existing job_api_test.py
guard was retained. `uv run pytest -q --durations=5` reported 26 passed in 3.75s,
including five import regressions with sockets, model construction/invocation,
and job-cache reads blocked. Live direct execution was not tested.

## Browser end-to-end test (cases E1 to E12)

The project owner reported that everything worked. The per-case results were not
shared with the assistant, so this record cannot list them. Add them here if a
case-by-case record is wanted.

## Not covered by this baseline

- The live Gemini security tests (security_tests.py --live) were not rerun for this record.
- Model answers vary between runs, so only their structure was judged.
- The known gaps in docs/HARDENING.md apply to this baseline unchanged.
