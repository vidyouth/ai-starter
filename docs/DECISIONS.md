# DECISIONS (ADR log)

Format: context, then the decision, the alternatives considered, and the consequences. Status is **Accepted** (approved by the user on 2026-12-02 or derived from RESEARCH.md) unless marked **Proposed**. These entries double as interview ammunition: each says what we chose, what we gave up, and why.

---

## ADR-01: Thin provider-agnostic LLM client, no LangChain wrappers
- **Context.** Provider switching (Gemini, Claude, OpenAI) is a headline feature. The wrapper packages are on fast-moving majors (langchain-google-genai 4.x, langchain-anthropic 1.x).
- **Decision.** Write our own `backend/app/ai/` client using the official SDKs (`google-genai`, `anthropic`, `openai`). It exposes `stream_text`, `complete_json` and `Embedder.embed`. Tokens reach LangGraph's stream through `get_stream_writer()`.
- **Alternatives.**
  - `init_chat_model` plus the LangChain wrappers: least glue, with automatic `messages` streaming and LangSmith tracing.
  - LiteLLM: another abstraction, with heavier dependencies.
- **Consequences.**
  - We own about 300 lines across 3 providers, and structured output works differently in each: Gemini `response_schema`, Anthropic forced tool-use, OpenAI `json_schema`.
  - `stream_mode="messages"` yields nothing. Token emission is explicit (`emit=True` only in the draft node), so planner and critic JSON can never leak into the chat.
  - No automatic tracing. `agent_runs.events` stands in for it.

## ADR-02: LangGraph plan-and-execute, not a ReAct tool-calling loop
- **Context.** We need a visible step timeline, the same behaviour on 3 providers, parallel tools to hit a 3 s first token, and a critic loop.
- **Decision.** The planner (cheap tier) emits a structured `Plan{steps, action}` in one `complete_json` call. A deterministic executor runs the steps, with independent steps concurrent, and then the gate, draft, critic and respond nodes follow. The critic loops back to `plan` with feedback. Guards: 3 iterations, 8 tool calls, 90 s.
- **Alternatives.**
  - ReAct with native tool calling (`bind_tools` / `create_react_agent`): flexible, but one LLM round-trip per tool, provider-specific tool-call formats, and harder to show as a plan.
  - A fixed pipeline with no planner: simplest, but not really "agentic", and it cannot re-query.
- **Consequences.**
  - The planner can only use tools and queries we expose. That is safer, but it cannot adapt mid-plan except through the critic loop.
  - The plan is shown up front in the UI, which demos well.

## ADR-03: The critic is deterministic code (numbers and refs), not an LLM judge
- **Context.** "No hallucinated numbers" is the trust claim engineer judges will probe. An LLM judging an LLM is non-deterministic, costs tokens, and is hard to defend.
- **Decision.**
  - Regex-extract the numbers, dates and markers from the draft.
  - Match them against a pool built from every tool output (rows, stats, chunk text, the question), with explicit tolerance rules: rounding to the shown precision, 1 % relative, 5 % after a hedge word, and min↔h and fraction↔% conversions.
  - Validate every `[S#]`, `[R:id]` and `[K#]`.
  - On failure, replan with a precise feedback message.
- **Alternatives.**
  - An LLM-as-judge critic: catches non-numeric errors, but it is slow, costly and flaky.
  - No critic, only prompt rules.
- **Consequences.**
  - The critic costs zero tokens, runs in milliseconds, and is unit-testable with tables of cases.
  - It does not check non-numeric claims. A cheap-LLM support check is a stretch goal.
  - The drafter is forced to get derived numbers from `compute_stats`, which is good provenance.

## ADR-04: Confidence is computed, and the agent refuses on weak evidence
- **Context.** LLM self-reported confidence is poorly calibrated and impossible to justify.
- **Decision.** The score is a weighted mean of three things: retrieval strength (cited-chunk similarity normalised between `min_similarity` and `strong_similarity`), data coverage (rows returned and cited), and the critic's verified ratio. It is penalised 0.9× per revision and capped at 0.35 if the answer stays unverified, then shown as a band with a breakdown. A pre-draft gate refuses when retrieval is below threshold and no records came back.
- **Alternatives.**
  - Ask the LLM for a 0-1 score.
  - Logprob-based scoring: not uniformly available across providers.
- **Consequences.**
  - The formula is explainable in one sentence.
  - The thresholds need calibration for gemini-embedding-001 (OPEN QUESTION). They live in `domain.yaml`, so each domain tunes its own.

## ADR-05: gemini-embedding-001 at 1536 dims, `vector(1536)` + HNSW cosine
- **Context.** pgvector 0.8.2 on our project (verified) can index plain `vector` with HNSW only up to 2000 dims. 3072 dims needs `halfvec`. Embeddings should not depend on the chat provider, and Anthropic has no embedding API.
- **Decision.** `gemini-embedding-001` with `output_dimensionality=1536`, task types `RETRIEVAL_DOCUMENT`/`RETRIEVAL_QUERY`, L2-normalised in code. HNSW index (`m=16, ef_construction=64`, cosine). An `embedding_model` column records the model, `app.cli reembed` re-embeds, and search filters on the model.
- **Alternatives.**
  - 3072 dims as `halfvec`: more complexity for a negligible gain at this corpus size.
  - `gemini-embedding-2`: no task_type, prefix conventions instead, and wrapper support unverified.
  - OpenAI `text-embedding-3-small` (also 1536): kept as the schema-compatible fallback (it still requires a re-embed).
- **Consequences.** Embeddings always need a `GEMINI_API_KEY`, even when Claude is the chat model. Changing the model means a re-embed, which is cheap at about 150 chunks.

## ADR-06: psycopg 3 async pool through the Supabase shared pooler in session mode (not supabase-py)
- **Context.** We need pgvector search, allow-listed parameterized SQL, COPY bulk loads and read-only transactions. The direct DB host is IPv6-only on the free tier, and many Windows and venue networks lack IPv6.
- **Decision.** `psycopg[pool]` `AsyncConnectionPool` (min 1, max 10) plus `pgvector` `register_vector_async`, connecting with `DATABASE_URL` through the shared pooler in session mode on :5432. Prepared statements work there. All SQL lives in the repo.
- **Alternatives.**
  - supabase-py (PostgREST): needs an RPC function per query and puts SQL in two places.
  - asyncpg: fast, but psycopg 3 has the better COPY and type ergonomics.
  - Transaction mode on :6543: only needed for serverless deploys.
- **Consequences.** The backend bypasses RLS as table owner, so security relies on the backend being the only writer. `SUPABASE_SERVICE_KEY` becomes unnecessary in the backend. The frontend still uses supabase-js, but only for Realtime.

## ADR-07: Domain pack seam, with generic core tables and concrete domain tables
- **Context.** On Dec 7 we must re-skin in under 1 hour. Running grep on the core for "machine" must find nothing. A fully generic framework is a known time trap.
- **Decision.**
  - One pack folder `domain/<id>/` holds `domain.yaml` (SQL allow-list, KPIs, charts, entities, Realtime config, thresholds, branding), the prompts, `seed.py`/`simulator.py`, the manuals, the golden set and the demo recordings.
  - Core tables are generic: `documents`, `doc_chunks`, `kpi_snapshots`, `agent_runs`, `llm_cache`, `eval_*`.
  - Domain tables are concrete (`machines`, `incidents`, `telemetry`, `failure_codes`) and live in one `*_domain_<id>.sql` migration. They are referenced only from the pack.
  - The frontend renders everything from `GET /api/domain`.
  - A CI test greps the core for `forbidden_in_core` terms.
- **Alternatives.**
  - A generic EAV schema (`entities`/`events` with JSONB): no migration per domain, but awkward SQL, weak typing and slower charts.
  - Fully config-generated tables (angle B in full): over-engineering.
  - Hard-coding the domain and parameterising later: refactor risk on hackathon day.
- **Consequences.**
  - A swap means one new migration, a new pack and a restart, with no core edits.
  - Pack `seed.py`/`simulator.py` are Python, so the pack is "config plus a little code", which is honest and flexible.
  - Domain shapes that don't fit "documents + records + time series + KPIs" need core work.

## ADR-08: The LLM never writes SQL; allow-listed, parameterized, read-only queries
- **Context.** Text-to-SQL is the classic hackathon demo risk (injection, destructive or slow queries).
- **Decision.** `query_records(query_name, params)`:
  - `query_name` is an enum built from the queries in `domain.yaml` with `agent: true`;
  - params are validated against typed specs and bound by psycopg;
  - the server-only `as_of` is injected;
  - each query runs `BEGIN READ ONLY` with `statement_timeout 3s` and a 200-row cap.

  KPIs and charts reuse the same allow-list. Every SQL statement is `EXPLAIN`-checked at startup.
- **Alternatives.**
  - LLM-generated SQL with a validator or a read-only role: more flexible, and much harder to make safe or predictable.
  - One REST endpoint per question type.
- **Consequences.** Questions the queries cannot express get a refusal or a partial answer. Adding a query is a 5-line YAML edit, a good hackathon-day task.

## ADR-09: SSE over `POST /api/chat`, read with fetch streams
- **Context.** Chat needs a request body (history, options) and one-way server push of typed events.
- **Decision.** FastAPI `StreamingResponse` with our own SSE framing (`event`/`id`/`data`, 15 s heartbeat, `error` and `done` terminators, cancel on disconnect). The browser reads the stream with `fetch` and a ReadableStream parser of about 40 lines, plus an `AbortController`.
- **Alternatives.**
  - `EventSource`: GET only, so the history would have to go into the URL.
  - WebSockets: bidirectional, which we don't need, and more lifecycle code.
  - `sse-starlette` or `@microsoft/fetch-event-source`: extra dependencies for little gain.
- **Consequences.** We own the parser, which needs tests. It is proxy-friendly, with `X-Accel-Buffering: no`.

## ADR-10: Realtime via `postgres_changes` on small tables; the simulator only INSERTs
- **Context.** The dashboard must update live with no auth and minimal moving parts.
- **Decision.** The simulator CLI inserts domain rows through the backend pool. The core KPI refresher then writes `kpi_snapshots`. supabase-js subscribes to the published tables (`kpi_snapshots`, `incidents`, `machines`, `documents`, `eval_*`) and invalidates TanStack Query keys. Telemetry is not published.
- **Alternatives.**
  - Broadcast: recommended by Supabase for scale, but private channels need Realtime Authorization and public ones let anyone publish.
  - Our own WebSocket hub in FastAPI.
  - Polling.
- **Consequences.** Zero Realtime code in Python. This is fine for demo scale (about 2 rows/s, under the 100 msg/s limit). Broadcast is the documented scale path.

## ADR-11: RLS on everywhere, explicit `GRANT SELECT` to anon, backend-only writes
- **Context.** Since 2026, new Supabase tables are not exposed to the Data API or Realtime without explicit grants. The anon key ships to the browser.
- **Decision.** Every migration enables RLS on every table. It revokes all privileges from `anon` and `authenticated`. Only dashboard tables get `GRANT SELECT` plus a `using (true)` select policy plus the publication. `doc_chunks`, `llm_cache` and `agent_runs` stay private. Nullable `user_id` columns plus the `get_current_user()` dependency form the auth seam.
- **Alternatives.** Disabling RLS (Supabase flags it, and it is a bad habit); relying on default grants (broken by the 2026 change).
- **Consequences.** A template block in every migration. Adding Supabase Auth later is a policy change plus one dependency, with no schema rewrite.

## ADR-12: Two caches, a call-level `llm_cache` and run-level demo recordings
- **Context.** Gemini free-tier limits are unknown and Claude/OpenAI budgets are about $5 each. The venue has internet, so the demo is live, but it needs a light fallback. The simulator changes the data, so exact prompt keys drift between runs.
- **Decision.**
  1. `llm_cache` table keyed by a hash of provider, model, purpose, prompt version and canonical request, with modes `off|read|read_write`. Evals always use `read_write`, so they resume after a 429.
  2. `demo/recordings.jsonl`: full SSE event sequences for the scripted questions, recorded live with `app.cli demo-record`. They replay when `DEMO_MODE=true`, or automatically when the live LLM fails before the first token. A visible "replay" badge and a `notice` event keep the demo honest.
- **Alternatives.** A call-level cache only (misses whenever data changes); full offline replay or Ollama (rejected by the user).
- **Consequences.** Two small mechanisms instead of one clever one. Replayed numbers can lag the live dashboard slightly, and the badge discloses it.

## ADR-13: Ingestion with pypdf, our own heading-aware splitter, and background processing
- **Context.** Upload must be "immediately answerable", with citations to a page and section, and safe limits.
- **Decision.**
  - pypdf extracts per page (in `asyncio.to_thread`). Headings come from a regex or the PDF outline. Our own Markdown heading splitter produces 800-1000 char chunks with about 120 overlap, never crossing pages. The heading path is prepended to the embedded text.
  - Limits: 10 MB, `.pdf/.md/.txt`, a `%PDF-` magic check, sha256 dedup.
  - The upload returns 202 plus `status` and processes in FastAPI `BackgroundTasks`.
  - A scanned PDF yields a clear `no_extractable_text` error.
- **Alternatives.**
  - PyMuPDF: AGPL.
  - pdfplumber: slower, only needed for tables.
  - langchain-text-splitters: a dependency for about 60 lines of logic.
  - Synchronous ingestion: simpler, but times out on large PDFs.
- **Consequences.** No OCR. The status UX (processing to ready) demos well. Moving to a queue later (`arq`) keeps the same API.

## ADR-14: Evals with oracle-computed expectations and critic on/off variants
- **Context.** Hard-coded expected numbers rot as the simulator inserts rows and time windows slide. Judges want evidence that the critic matters.
- **Decision.**
  - Golden JSONL cases declare their expected numbers as **oracle** allow-listed queries, evaluated at run time.
  - Metrics: tool choice, citation hit, numeric accuracy, groundedness (critic ratio), refusal correctness, must-mention.
  - Each batch runs the variants `critic_on` and `critic_off`. In `critic_off` the critic is observe-only, so it still scores but does not loop.
  - Runs go through the in-process graph, temperature 0, cache `read_write`.
- **Alternatives.** Hard-coded numbers against a frozen DB snapshot; LLM-as-judge scoring (cost and noise); Ragas or DeepEval (heavy dependencies, a generic fit).
- **Consequences.** Evals stay valid while the demo runs live. "Critic on: X % vs off: Y %" becomes a headline slide. The oracle queries must exist in `domain.yaml`, which keeps the golden set and the allow-list in sync.

## ADR-15: Stateless chat API, with history from the client and the trace in `agent_runs`
- **Context.** We need a scalability story and minimal persistence work, but also inspectable runs.
- **Decision.** The client sends the last 10 turns. The server keeps no session state. Each run persists one `agent_runs` row (events minus tokens, final payload, latency, verdict), viewable via `/api/runs/{id}` and linked from eval results.
- **Alternatives.** Server-side `conversations`/`messages` tables (more CRUD, needed only with auth); LangGraph checkpointers (unnecessary without interrupts or resume).
- **Consequences.** History is lost on page reload unless cached in `localStorage` (acceptable). Horizontal scaling is trivial.

## ADR-16: Testing with in-process fakes plus a pgvector service container for DB tests
- **Context.** "Every endpoint tested with the LLM mocked." The dev laptop has no Docker. CI must be green without API keys.
- **Decision.**
  - `FakeLLM` and `FakeEmbedder` (deterministic hash vectors) are injected via FastAPI dependency overrides.
  - Repositories sit behind small interfaces, with in-memory fakes for API tests.
  - `@pytest.mark.db` tests run when `DATABASE_URL_TEST` is set. CI provides `pgvector/pgvector:pg17` plus an init script that creates `anon`, `authenticated` and `supabase_realtime`, so the migrations apply unchanged.
  - Evals with real LLMs are separate (CLI).
- **Alternatives.** Testing against the cloud Supabase project in CI (needs secrets, flaky, pollutes data); mocking SQL entirely (misses real query bugs).
- **Consequences.** We maintain a small CI init script. Critic and confidence get the densest unit tests.

## ADR-17: The domain config is YAML, loaded with PyYAML
- **Context.** `domain.yaml` holds multi-line SQL and is hand-edited under time pressure.
- **Decision.** YAML with `yaml.safe_load`, validated by the `DomainPack` Pydantic model.
- **Alternatives.** TOML via stdlib `tomllib`: zero dependencies, but clumsier for nested lists of objects. JSON: no comments, painful multi-line SQL.
- **Consequences.** One new dependency (`pyyaml`). Approved 2026-12-02.

## ADR-18: All migrations applied up front through the Supabase MCP, saved as files
- **Context.** The build runs partly unattended (a night shift for L1-L2). A migration needs a human present for approval and secrets, so it must not appear mid-build.
- **Decision.** L0 writes and applies **all** migrations (`core_base`, `core_rag`, `domain_manufacturing`, `core_live`, `core_evals`) with the Supabase MCP `apply_migration` while the human is present. Each is also kept in `supabase/migrations/`. No supabase CLI (an earlier proposal, rejected by the user).
- **Alternatives.** Supabase CLI `db push` (needs the DB password at push time); a custom `app.cli migrate` runner (duplicates tracking); one migration per layer applied as each layer lands (blocks the unattended shift).
- **Consequences.** Schema is fixed before the agent and live layers exist, so L0 needs extra care on RLS, GRANTs and the Realtime publication. Later schema gaps get a new numbered file plus a human flag. Approved 2026-12-02.

## ADR-19: Scope, calendar and defaults for the 2026-12-02 build
- **Context.** Dec 4-6 are reserved (mock hackathon, interviews), so the build window is tonight plus Dec 3.
- **Decision.** Tonight: L0 (attended), then L1 and L2 as a night shift. Dec 3: L3a, L3b and a lean MZ. Stretch: OpenAI provider, deployed backup, docker-compose, the 390 px pass. The golden set has 12 cases, and critic on vs off is kept. Non-numeric claim checking stays stretch. Fault injection is on the roadmap, visibly labelled and off by default. Every non-secret env var has a default in `config.py`, `.env` holds only secrets plus `DATABASE_URL`, and `SUPABASE_SERVICE_KEY` is dropped.
- **Alternatives.** The full 42 h plan over Dec 3-6 (conflicts with the reserved days).
- **Consequences.** The starter ships with Gemini and Anthropic only until the stretch items land. Approved 2026-12-02.

## ADR-20: Retrieval thresholds calibrated from a labelled question set (T28)
- **Context.** `min_similarity` 0.55 / `strong_similarity` 0.78 were placeholders (ARCHITECTURE risk 6). Embeddings are `gemini-embedding-001` at 1536 dims, cosine similarity.
- **Method.** `uv run python -m app.cli calibrate-retrieval [--write]` embeds 10 answerable and 6 off-topic questions (`domain/manufacturing/calibration_questions.yaml`), runs the real `ChunksRepo.search` (top_k 6) against the 4 ingested manuals (45 chunks) and records each question's top-1 similarity. `min` = midpoint of (highest off-topic max, 20th percentile of answerable maxes) when separated, else off-topic max + 0.01; `strong` = median of answerable maxes. `--write` updates only the retrieval line of `domain.yaml`, and only when the targets hold (all off-topic < min, >= 80 % answerable >= min).
- **Numbers (2026-12-03).** Answerable top-1: min 0.700, p20 0.715, median 0.749, max 0.801. Off-topic top-1: min 0.472, median 0.498, max 0.529. Gap 0.529 to 0.700. Result: `min_similarity` 0.62, `strong_similarity` 0.75. 10/10 answerable pass, 6/6 off-topic refused.
- **Alternatives.** Keeping 0.55 (cookie and vacation-policy questions reach 0.51-0.53, too close); a per-query reranker (extra latency and cost).
- **Consequences.** Only 16 questions: re-run after adding manuals or changing the embedding model, and add near-domain off-topic cases (e.g. "how do I service a car engine") once the golden set grows. Confidence bands now span 0.62 to 0.75. EXPLAIN on the real query (45 chunks) chooses `doc_chunks_embedding_hnsw` naturally.

## ADR-21: Plan node uses a flattened LLM schema; Anthropic keeps forced tool-use (T42)
- **Context.** The contract `Plan` has `PlanStep.args` as a union and `QueryRecordsArgs.params` as a free dict. T11 flagged that Gemini's `response_schema` may reject it. Live test (gemini-3.5-flash-lite, google-genai, Developer API, 2026-12-03): `complete_json(Plan)` fails with "additionalProperties is only supported in Gemini Enterprise Agent Platform mode". Separately, Anthropic now offers native structured output (`output_config={"format": {"type": "json_schema", ...}}` and `messages.parse(output_format=Model)`, present in the installed SDK 2.16), next to the forced tool-use that `AnthropicLLM._json_once` uses.
- **Decision.** (1) The planner asks the LLM for `LlmPlan` (`app/agent/nodes/plan.py`): each step has `args` with every tool's fields as optional keys, and `params` is a list of `{name, value}` string pairs. No free dict, no union, so the same schema works on Gemini and Anthropic. The node converts it to the contract `Plan`, coercing param values by the query's `ParamSpec` and validating with `validate_params` and `ARGS_MODELS`, plus domain rules (agent-exposed query names only, 6 steps or fewer, unique ids, `depends_on` naming earlier steps, `compute_stats.dataset` naming a `query_records` step). The contract `Plan` and docs/API.md are unchanged. (2) Anthropic stays on forced tool-use. Native structured output gives the same guarantee (schema-shaped JSON, with unsupported constraints such as `pattern` and most `maxItems` demoted to descriptions in strict mode, exactly as for tool schemas), so it brings no accuracy gain, while forced `tool_choice` works on every Claude model we may demo with and is what `test_anthropic.py` covers. Revisit only if a demo model rejects forced tool-use or we need native streaming of JSON.
- **Alternatives.** A custom sanitised JSON schema per provider (more code, two schema paths); `params` as a JSON string (loses schema guidance); switching Anthropic to `messages.parse` now (no key to verify live tonight, and no benefit).
- **Consequences.** Replies that pass the schema but break domain rules get one re-ask that quotes the problem, then the single `search_docs(question)` fallback. `LLMError(invalid_output)` from `complete_json` (already one schema-repair retry inside) goes straight to the fallback; other LLMErrors propagate to the graph. New prompt `plan_v2.md` (the flat arg format); `plan_v1.md` is kept for history. Planner hints in the pack now name the compute_stats step explicitly (without them the cheap model often dropped it).
