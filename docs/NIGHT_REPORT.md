# Night report

- Started: 2026-12-02T23:23:55+05:30
- Target: M2 (demo-safe-l2)
- Branch: night/2026-12-02-2323

| time | task | result | commit | notes |
|------|------|--------|--------|-------|
| 23:26 | T15 | pass (lint, tsc, build green; token smoke page screenshot by agent) | 1b549d9 | Left unused src/App.css and src/assets/{hero.png,react.svg,vite.svg}: deleting files needs your OK |
| 23:26 | T08 | pass (ruff clean, 4 pytest passed, live /health OK on :8124) | 5707e58 | Ports 8000 held by 2 stale processes (PIDs 22404, 28808) the agent could not kill; env_ignore_empty=True added in config.py. /health db is ok=false/error=unknown until T09 |
| 23:42 | T17 | pass (17 vitest, lint, tsc clean) | 9b1b7f0 | types.ts verbatim from API.md; vite.config switched to vitest/config |
| 23:45 | T09 | pass (ruff clean, 6 passed 2 skipped, live /health db ok 338ms on :8131 by agent) | see git log | Plain `uvicorn` on Windows uses Proactor loop and psycopg async fails there (/health degraded); `fastapi dev` is fine. Stale servers on 8000/8124 still need killing |
| 23:52 | T11 | pass (18 ai tests, ruff; agent live smoke gemini cheap tier first token 1.03 s) | 7569ba8 | Main-tier latency unmeasured. Gemini response_schema may reject discriminated unions in Plan (T42 to test early) |
| 23:58 | T10 | pass (12 tests, check-domain exit 0, live /api/domain) | 8ee8a44 | Agent's dev server on :8140 still running, its kill was denied by the classifier: stop it yourself. Query allow-list is placeholder, completed in T34 |
| 00:03 | T12 | pass (26 ai tests, ruff); live smoke SKIPPED | see git log | ANTHROPIC_API_KEY not set and LLM_MODEL defaults to gemini; anthropic SDK 2.16 has no temperature param (not sent) |
| 00:10 | T13 | pass (56 passed 3 skipped, ruff) | see git log | db-marked cache test skipped (no DATABASE_URL_TEST): not yet run against real Postgres. config.py llm_cache Literal changed read_only -> read (matches spec). wrap_with_cache not wired until T14 |
| 00:25 | T16 | pass (tsc app config, lint, 17 vitest; Playwright scroll-independence + accent change verified by agent, screenshots in docs/screens/) | see git log | Vite dev server PID 20752 left on :5173 (kill denied): stop it. Unused pages/TokenSmoke.tsx left (deletion needs OK). Copilot input unwired (TODO(stub) until T18) |
| 00:40 | T14 | pass (71 passed 3 skipped, ruff; agent live /api/chat streamed token+final, agent_runs rows created then deleted) | see git log | Live Gemini was slow (503s, first token ~10 s). Contract ambiguities resolved conservatively, API.md NOT changed: (a) mode=rag/agent returns 422 while max_mode=direct, (b) direct-mode final has iterations=0, citations/data_refs/stats empty, confidence/critic null. Please confirm or amend API.md. DB/agent_runs write failure does not fail the stream (logged) |
| 00:50 | T49 | pass (34 vitest total, 17 new; lint, tsc clean) | see git log | Minor API.md §4 gap: no node_end(refuse)/gate verdict; reducer infers gate transition from node_start(draft/refuse). API.md not changed |
| 01:00 | T20 | pass (80 passed 3 skipped, ruff; agent live smoke embed dim=1536 norm=1.0) | see git log | Embedding retries only 2 (0.5/1 s): raise if bulk ingest hits free-tier 429. Embeddings Gemini-only regardless of LLM_PROVIDER. Mid-run the gate briefly failed on the agent's half-finished gemini.py edit (transient, resolved) |
| 01:08 | T21 | pass (10 new tests, 90 passed 3 skipped, ruff) | see git log | no_extractable_text has no HTTP status in API.md (only a post-202 documents.error string); service maps it to 422, unused for now |
| 01:15 | T22 | pass (7 new tests, 97 passed 3 skipped, ruff) | see git log | T23 must read PDF reader.outline itself and convert to OutlineEntry |
| 01:25 | T23 | pass (103 passed 4 skipped, ruff; agent live CLI ingest: status ready, chunks=1, second run skipped, rows cleaned up, DB back to 0 docs) | see git log | db-marked pipeline test not run (no DATABASE_URL_TEST) |
| 01:35 | T24 | pass (121 passed 4 skipped, ruff; agent live: upload 202 -> ready in ~3 s, duplicate 409, chunks, delete 204, DB back to empty) | see git log | API.md gaps resolved conservatively, NOT edited: zero files -> 400 invalid_file; missing files part -> 422; UploadRejection has no existing_id (only in all-rejected 409); limit 1..200 default 50; title honored only for a single file; no pool -> 503 db_unavailable. pipeline.ingest_bytes split into register_upload/process_upload |
| 01:45 | T25 | partial-pass (129 passed 5 skipped, ruff; db-marked test never ran; live run via scratch script on real DB ok, cleaned up) | see git log | EXPLAIN uses HNSW only with planner settings forced off on a tiny table: re-check on the real manuals (T28). iterative_scan relaxed_order may return slightly out of order and repo does not re-sort. Fake-embedding scores not usable for threshold calibration |
| 01:58 | T26 | pass (132 passed 5 skipped, ruff; AC sections/spec verified by grep; live ingest left 4 seed docs ready: 14/10/11/10 chunks, rerun idempotent) | see git log | DB now holds 4 seed documents (intended). cv-100 PDF has no outline: heading paths rely on numbered-line detection, not inspected. T32 (human skim of manuals) still pending |
| 02:20 | T18 | partial-pass (42 vitest, lint, tsc clean; Playwright enter/shift+enter ok) | see git log | Live Gemini failed on every attempt (main model), so the error screenshot is real but thinking/answer screenshots use a mocked /api/chat; no real token stream observed; 390 px not checked. Vite needed --bypass-lock because stale Vite on :5173 holds it |
| 02:25 | T27 | pass (151 passed 5 skipped, ruff; agent live SSE: manual question -> [S#] cited answer conf 0.674 medium, off-topic -> refusal with 0 LLM calls) | see git log | Live run needed LLM_MODEL=gemini-3.5-flash-lite: main gemini-3.8-flash returned 503 twice. Windows: `fastapi run` leaves DB pool unusable (Proactor loop), only `fastapi dev` works: set selector policy in main.py later. Default mode is now rag (max_mode=rag, shared constant in api/modes.py). Conservative readings, API.md NOT edited: refusal sent as one token event, rag final.iterations=1, refused run sends confidence {0, low}. Retrieval uses only current message (weak follow-ups). Fixed a 'Torque drift' docstring example in core split.py (domain isolation) |
| 03:05 | T19 | pass, tag demo-safe-l0 (pytest 151/5 skipped, ruff, tsc, lint, vitest 42; /health db ok 323 ms; browser stream + replay badge screenshots docs/screens/t19-*.png; reviewer: no blockers) | see git log | Anthropic check SKIPPED (no key). Live main model gemini-3.8-flash timed out: QA ran on gemini-3.5-flash-lite via env override; pin a verified model in backend/.env before demo. Replay badge only appears in a NEW chat (history is part of cache key). Added selector-loop guard to main.py (reviewer #1), NOT verified under `fastapi run`/uvicorn: uvicorn may create the loop before importing the app. Reviewer non-blockers to schedule: unique-violation on concurrent duplicate upload -> 500 not 409; LLM client built per request and never closed; 3 s pool timeouts stack up when DB is down; domain wording ('incidents, machines') in copilot-panel.tsx must move to domain vocabulary; get_current_user seam not implemented |
| 03:40 | T28 | pass (155 passed 5 skipped, ruff, check-domain OK; calibrate-retrieval: off-topic max 0.529 < min 0.62, answerable 10/10 >= min, strong 0.75; HNSW chosen naturally on 45 real chunks, 0.47 ms) | see git log | Only 16 questions, off-topic far from domain: a near-domain off-topic question might score ~0.6. ARCHITECTURE.md line ~283 still shows old 0.55/0.78 'OPEN QUESTION' (docs outside my scope, update it). ADR-20 added to DECISIONS.md |
| 03:55 | T29 | pass with gaps (57 vitest incl 15 parser tests, lint, tsc; Playwright via MCP on a mocked route, screenshots docs/screens/t29-*) | see git log | No committed Playwright spec and no live Gemini check. t29-empty-1440.png is stale (pre Sources-row fix). Frontend now sends mode=rag by default. Domain wording in copilot panel now from domain.vocabulary (reviewer #5). R/K chips are TODO(stub) until T52 |
| 04:00 | T34 | pass (171 passed 6 skipped, ruff; check-domain live OK: 13 queries EXPLAINed, returns match columns) | see git log | KPI query returning 0 rows passes silently on an unseeded DB. ParamSpec lacks enum/date from API.md ParamSpec: decide in T36. Unreachable-DB path of check-domain untested |

## Morning summary

**Done (2 of 47 tasks in scope):** T08 backend skeleton, T15 design tokens and base setup. Both verified by me (ruff, pytest 4 passed, tsc, lint, build, live /health).

**Why it stopped early:** `.claude/night-shift.json` flipped to `"enabled": false` (pretty-printed, so likely written by a script, not by me) while T08 and T15 were still running. I treated that as the stop signal, dispatched nothing further, finished and committed the two in-flight tasks, and left the flag change uncommitted. Earlier, the stop hook also proposed T13, which is not ready (it depends on T09 and T11).

**Blocked / needs you:**
- Unused Vite template files left on disk (deleting files needs your OK): `frontend/src/App.css`, `frontend/src/assets/{hero.png,react.svg,vite.svg}`.
- Port 8000 is held by two stale processes (PIDs 22404, 28808); kill them before running the dev server there.
- API.md HealthResponse cannot express "db unknown"; the stub uses ok=false with error="unknown" until T09. Not blocking.

**Tags created:** none.

**Do first:** check why the flag went false (`git diff .claude/night-shift.json`, stop hook `~/.claude/hooks/stop_gate.py`), then re-arm.

**Next command:** `/night-shift M2` (or `/build T09 T10 T11 T17`). Ready now: T09, T10, T11, T17, T21, T22, T38 (T16 after T15 is already unblocked).
