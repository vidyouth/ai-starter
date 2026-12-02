# ARCHITECTURE: AI Ops Copilot (HackForge starter)

Status: APPROVED 2026-12-02 (with the scope changes in §15 and the answers in §17). Inputs: `docs/PROBLEM.md` (chosen angle), `docs/RESEARCH.md` (decisions). Contracts: `docs/API.md`, `docs/DATA.md`. Rationale for every choice: `docs/DECISIONS.md` (ADR-xx references below).

## 1. Summary

A stateless FastAPI backend runs a **LangGraph plan-and-execute agent** over three typed, read-only tools (`search_docs` on pgvector, `query_records` on an allow-list of parameterized SQL, `compute_stats` in Python). Its answer streams over SSE into a React copilot panel, with a live step timeline. Every draft goes through a **deterministic code critic**, which extracts each number and reference and matches it against the tool outputs. On a mismatch it loops back to the planner. The final answer carries clickable citations `[S1]`, data references `[R:INC-1042]` and stat references `[K1]`, plus a **computed confidence score** (retrieval similarity, data coverage and critic verdict; never self-reported). When evidence is weak, the agent refuses. Next to the copilot sits a Recharts dashboard. A simulator inserts rows into Postgres, and Supabase Realtime (`postgres_changes`) pushes them to the browser. Everything domain-specific (SQL allow-list, KPIs, charts, prompts, seed, manuals, golden set, branding) lives in one **domain pack** (`domain/manufacturing/`). The core contains no domain words, and a CI grep test enforces that.

**Why it wins:**

| Criterion | How this design scores |
|---|---|
| Works end to end reliably | Each layer is tagged `demo-safe-*`. Seed data is deterministic. Recorded demo runs replay on LLM failure. Tools are read-only. |
| Architecture depth that is genuinely used | Every box in the diagram shows on stage: plan, tools, critic loop, confidence, Realtime, evals with critic on/off. |
| Visual polish | Streamed step timeline, citation chips that open a source viewer, a confidence badge with breakdown, KPI cards that tick live. |
| Easy to re-skin | One pack folder plus one domain migration. The frontend renders from `GET /api/domain`. `SWAP_DOMAIN.md` targets under 1 hour. |
| Trustworthy AI (inferred Bosch criterion) | Numbers are checked by code, not by another LLM. Confidence is computed. The LLM never writes SQL. |

## 2. Component diagram

```mermaid
flowchart LR
  subgraph Browser["Browser: React + TS (Vite), Tailwind, shadcn/ui"]
    Shell["App shell: sidebar, top bar, dark theme"]
    Dash["Dashboard: KPI cards, Recharts, live feed"]
    Copilot["Copilot panel: stream, step timeline, chips, confidence"]
    DocsPage["Documents page"]
    EvalsPage["Evals page"]
    SBJS["supabase-js Realtime (anon key, read-only)"]
  end

  subgraph API["FastAPI backend (stateless, async)"]
    Routers["Routers /api/*: health, domain, chat SSE, documents, kpis, charts, records, refs, runs, evals"]
    Loader["Domain loader + validator"]
    Ingest["Ingestion: pypdf, heading-aware splitter"]
    EvalRunner["Eval runner"]
    LiveSvc["KPI refresher"]
  end

  subgraph AIL["AI layer (backend/app/ai, agent, tools)"]
    Graph["LangGraph agent: plan, tools, gate, draft, critic, respond"]
    Tools["Typed tools: search_docs, query_records, compute_stats"]
    Critic["Critic + confidence (deterministic code)"]
    LLM["Thin LLM client: gemini, anthropic, openai"]
    Emb["Embedder: gemini-embedding-001 @ 1536"]
    Cache["llm_cache + demo recordings"]
  end

  subgraph Supa["Supabase cloud"]
    PG[("Postgres + pgvector: core + domain tables")]
    RT["Realtime: postgres_changes"]
  end

  subgraph Ext["External LLM APIs"]
    Gemini["Gemini API"]
    Claude["Anthropic API"]
    OpenAI["OpenAI API"]
  end

  Pack[["domain/manufacturing: domain.yaml, prompts, seed, manuals, golden set, recordings"]]
  Sim["Simulator CLI: app.cli simulate"]

  Copilot -- "POST /api/chat (SSE)" --> Routers
  Dash -- "GET /api/kpis, /api/charts" --> Routers
  DocsPage -- "POST /api/documents" --> Routers
  EvalsPage -- "POST /api/evals/runs" --> Routers
  Shell -- "GET /api/domain" --> Routers
  RT -- "INSERT/UPDATE events" --> SBJS
  SBJS --> Dash
  PG --> RT

  Routers --> Graph
  Routers --> Ingest
  Routers --> EvalRunner
  EvalRunner --> Graph
  Graph --> Tools
  Graph --> Critic
  Graph --> LLM
  Tools --> Emb
  Tools -- "psycopg pool, READ ONLY txn" --> PG
  Ingest --> Emb
  Ingest --> PG
  LLM --> Cache
  Cache --> PG
  LLM --> Gemini
  LLM --> Claude
  LLM --> OpenAI
  Emb --> Gemini
  Loader --> Pack
  Sim --> PG
  Sim --> LiveSvc
  LiveSvc --> PG
```

## 3. Core demo flow

### 3.1 Copilot question (the 90-second centrepiece)

```mermaid
sequenceDiagram
  autonumber
  actor U as Engineer
  participant FE as React app
  participant API as FastAPI /api/chat
  participant G as LangGraph agent
  participant L as LLM client
  participant T as Tools
  participant E as Gemini embeddings
  participant DB as Postgres + pgvector

  U->>FE: "Why does line 3 keep stopping and what should we do?"
  FE->>API: POST /api/chat ChatRequest {message, history, mode: agent}
  API-->>FE: SSE run_start
  API->>G: graph.astream(state, stream_mode=[updates, messages, custom], version=v2)
  loop iteration 1..max_iterations (3), until the critic passes
    G-->>FE: node_start(plan)
    G->>L: complete_json(Plan, tier=cheap, critic_feedback)
    L-->>G: Plan {steps, action}
    G-->>FE: plan
    par independent steps run concurrently
      G->>T: search_docs(SearchDocsArgs)
      T->>E: embed(query, RETRIEVAL_QUERY, 1536)
      T->>DB: HNSW cosine top-k on doc_chunks
      DB-->>T: chunks + similarity
      T-->>G: SearchDocsResult [S1..Sn]
    and
      G->>T: query_records(QueryRecordsArgs)
      T->>DB: allow-listed SQL, READ ONLY, statement_timeout 3s
      DB-->>T: rows
      T-->>G: QueryRecordsResult (dataset q1, R:ids)
    end
    G->>T: compute_stats(ComputeStatsArgs on dataset q1)
    T-->>G: ComputeStatsResult [K1..]
    G-->>FE: tool_call / tool_result per step
    G->>G: evidence gate
    break max similarity < min_similarity AND no record rows
      G-->>FE: final {refused: true, nearest sources}
      API-->>FE: done
    end
    G->>L: stream_text(draft prompt + evidence, tier=main)
    L-->>FE: token events (draft vN, via get_stream_writer)
    G->>G: critic: extract numbers + refs, match to tool outputs
    G-->>FE: critic {verdict, mismatches, action}
    opt verdict = fail AND iteration < max
      G-->>FE: draft_reset (loop back to plan with critic feedback)
    end
  end
  G->>G: respond: computed confidence, citations, data refs
  G-->>FE: final {answer, citations, data_refs, stats, confidence}
  API->>DB: INSERT agent_runs (trace, latency, verdict)
  API-->>FE: done
  FE-->>U: answer with clickable S/R/K chips + confidence badge
```

Every arrow maps to a contract. The HTTP and SSE arrows are in API.md §3-4. The tool arrows are in API.md §9. The LLM and embedder arrows are the internal Protocols in API.md §10. The DB arrows are the tables in DATA.md.

### 3.2 Live dashboard tick

```mermaid
sequenceDiagram
  participant S as Simulator (app.cli simulate)
  participant DB as Postgres
  participant RT as Supabase Realtime
  participant FE as React dashboard
  participant API as FastAPI
  S->>DB: INSERT domain rows (pack simulator.tick)
  S->>DB: run KPI queries from domain.yaml, INSERT kpi_snapshots
  DB-->>RT: WAL change (published tables only)
  RT-->>FE: postgres_changes INSERT kpi_snapshots / incidents
  FE->>FE: update KPI card (animated), toast for feed table
  FE->>API: GET /api/charts/{key} (TanStack invalidation, throttled 2s)
```

## 4. Components and owner lanes

Lanes match the project agent types: **backend**, **ai**, **frontend**, **data**, **devops**.

| Component | Responsibility | Tech | Lane |
|---|---|---|---|
| App shell | Sidebar, top bar, dark theme, branding from `/api/domain`, provider/demo badges | React, Tailwind, shadcn/ui, react-router | frontend |
| Copilot panel | SSE client, token rendering (rAF-batched), step timeline, S/R/K chips, source/record drawers, confidence badge | fetch + ReadableStream SSE parser (own code), react-markdown, motion | frontend |
| Dashboard | KPI cards, charts from `ChartSpec`, live feed, Realtime subscriptions | Recharts, TanStack Query, supabase-js | frontend |
| Documents page | List, upload (drag-drop), status, chunk count, delete, chunk viewer | TanStack Query mutations | frontend |
| Evals page | Run evals, progress, per-metric bars, critic on vs off, case drill-down | Recharts, Realtime on `eval_results` | frontend |
| API layer | Routers, error envelope, SSE framing, disconnect handling, CORS | FastAPI, Pydantic v2 | backend |
| Settings | Env parsing and validation | pydantic-settings | backend |
| DB layer | Async pool, `register_vector_async`, repositories (all SQL in repo) | psycopg 3 + psycopg_pool, pgvector-python | backend |
| Domain loader | Load and validate `domain.yaml`, EXPLAIN every SQL at startup, expose `DomainPublic` | Pydantic, PyYAML | backend |
| `query_records` executor | Allow-list lookup, param validation, READ ONLY txn, row cap | psycopg | backend |
| Ingestion | Validate upload, extract (pypdf per page in `to_thread`), split, embed, insert, status | pypdf, own splitter | backend |
| LLM client | `stream_text`, `complete_json` over 3 providers, retries, timeouts, usage | google-genai, anthropic, openai SDKs | ai |
| Embedder | Batch embed, task types, L2-normalise, 1536 dims | google-genai | ai |
| LLM cache + demo replay | Call-level cache (`llm_cache`), run-level recordings (JSONL) | Postgres, JSONL | ai |
| Agent graph | plan / tools / gate / draft / critic / respond, guards, stream events | LangGraph | ai |
| `search_docs`, `compute_stats` | Retrieval with threshold; stats ops over datasets | pgvector SQL, `statistics` stdlib | ai |
| Critic + confidence | Number and ref extraction, matching, verdict, confidence formula | Python `re`, `decimal` | ai |
| Eval harness | Golden JSONL, oracle numbers, scoring, variants, CLI + background task | Python, asyncio | ai |
| Migrations + RLS | Core and domain migrations, RLS, GRANTs, Realtime publication | SQL, Supabase CLI (npx) | data |
| Seed + simulator | Deterministic seed (`random.Random(42)`), degradation ramps, live ticks, scenario | pack `seed.py`/`simulator.py`, psycopg COPY | data |
| Domain pack content | Manuals, prompts, golden set, `domain.yaml`, demo questions | Markdown, YAML, JSONL | data (+ ai for prompts and evals) |
| CI / compose / README | GitHub Actions (ruff, pytest, tsc, grep test), docker-compose, run docs | GH Actions, Docker | devops |

## 5. Repo layout

```
backend/
  pyproject.toml, uv.lock
  app/
    main.py              # app factory, lifespan (pool, domain load, recordings load), CORS, error handlers
    settings.py          # pydantic-settings; all env vars (section 12)
    cli.py               # check-domain | seed | simulate | ingest | reembed | eval | demo-record
    api/                 # routers: health, domain, chat, documents, kpis, charts, records, refs, runs, evals
      sse.py             # SSE framing, heartbeat, disconnect -> cancel
      errors.py          # ApiError envelope
    ai/                  # provider-agnostic client (no domain knowledge)
      base.py            # LLMClient / Embedder Protocols, Message, Usage, errors
      gemini.py, anthropic.py, openai.py
      embeddings.py      # gemini-embedding-001, task types, normalise
      cache.py           # llm_cache read/write wrapper
      replay.py          # demo recordings: match, replay, record
    agent/
      graph.py           # StateGraph wiring + routing functions
      state.py           # AgentState, Evidence
      nodes/             # plan.py, tools.py, gate.py, draft.py, critic.py, respond.py, refuse.py
      critic/            # numbers.py (extract/match), refs.py (marker validation)
      confidence.py
      events.py          # typed custom events emitted through get_stream_writer()
      prompts/           # core structural prompts (generic; {persona} etc. filled from pack)
    tools/               # schemas.py, search_docs.py, query_records.py, compute_stats.py
    db/                  # pool.py, repos/ (documents, chunks, runs, cache, kpis, evals)
    domain/              # loader.py, models.py (DomainPack), validate.py  (generic loader, never domain content)
    ingest/              # validate.py, extract.py, split.py, pipeline.py
    live/                # kpi_refresh.py, simulator_runner.py
    evals/               # golden.py, oracle.py, scoring.py, runner.py
  tests/                 # unit + API tests (FakeLLM, FakeEmbedder), db-marked integration tests, test_domain_isolation.py
frontend/
  src/
    api/                 # client.ts, sse.ts (parser), types.ts (mirrors API.md section 2)
    lib/                 # supabase.ts, format.ts, markers.ts (S/R/K parsing)
    hooks/               # useDomain, useChatStream, useRealtimeTable, useKpis
    components/
      ui/                # shadcn
      layout/ chat/ timeline/ evidence/ dashboard/ documents/ evals/
    pages/               # DashboardPage (with copilot panel), DocumentsPage, EvalsPage, RunPage
domain/
  manufacturing/
    domain.yaml          # THE config (section 6)
    prompts/             # persona.md, planner_hints.md, refusal.md
    seed/                # seed.py, simulator.py
    docs/                # 4 synthetic manuals (.md, one also as .pdf) + README (marked synthetic)
    evals/golden.jsonl
    demo/                # questions.yaml, recordings.jsonl
supabase/migrations/     # core_* and domain_* migrations (DATA.md section 1)
docker-compose.yml       # MZ
.github/workflows/ci.yml # MZ
docs/
```

## 6. Domain-pack contract

`DOMAIN=<id>` selects `domain/<id>/`. The loader validates the whole pack at startup with the `DomainPack` Pydantic model. Run `uv run python -m app.cli check-domain` to validate without starting the server. **A pack must provide:**

| Item | Path | Contract |
|---|---|---|
| Config | `domain.yaml` | Schema below. Validated, and every SQL is `EXPLAIN`ed against the DB at startup. |
| Domain schema | `supabase/migrations/*_domain_<id>.sql` | Tables, indexes, RLS + GRANT, publication (DATA.md template). Lives in `supabase/migrations/` because the Supabase CLI requires that. |
| Prompts | `prompts/persona.md`, `prompts/planner_hints.md`, `prompts/refusal.md` | Plain Markdown, inserted into the core prompt templates. No JSON-format instructions (the core owns those). |
| Seed | `seed/seed.py` | `async def seed(conn: AsyncConnection, rng: random.Random, anchor: datetime) -> SeedReport`. Must be deterministic for a fixed `rng` and `anchor`. |
| Simulator | `seed/simulator.py` | `async def tick(conn, rng, now: datetime, scenario: str \| None) -> TickReport`. Inserts rows only; the core refreshes KPIs after each tick. |
| Manuals | `docs/*.md\|.pdf\|.txt` | Ingested by `seed` through the normal ingestion pipeline (same code path as upload). |
| Golden set | `evals/golden.jsonl` | 20+ cases, format in DATA.md §6. |
| Demo questions | `demo/questions.yaml`, `demo/recordings.jsonl` | Scripted questions; recordings written by `app.cli demo-record`. |

`domain.yaml` (abridged; the full manufacturing version ships in the pack):

```yaml
id: manufacturing
version: 1
branding: { app_name: "LineSight Copilot", tagline: "Ops copilot for plant engineers", accent: "#22d3ee", icon: "factory" }
vocabulary: { entity: "machine", entity_plural: "machines", event: "incident", event_plural: "incidents" }
prompts: { persona: prompts/persona.md, planner_hints: prompts/planner_hints.md, refusal: prompts/refusal.md }
agent:
  retrieval: { top_k: 6, min_similarity: 0.55, strong_similarity: 0.78 }   # OPEN QUESTION: calibrate in L1
  max_iterations: 3
  max_tool_calls: 8
suggested_questions: ["Why does line 3 keep stopping and what should we do?", "..."]
queries:                 # THE allow-list. Only SQL that ever runs for agent/KPI/chart purposes.
  incidents_by_line:     # names are pack-owned, so domain words are fine here
    agent: true          # exposed to the LLM as a query_records option
    description: "Incidents on one production line in the last N days, newest first."
    sql: |
      select i.id, i.machine_id, m.type as machine_type, i.failure_code, i.severity, i.status,
             i.started_at, i.resolved_at, i.downtime_min
      from incidents i join machines m on m.id = i.machine_id
      where m.line = %(line)s and i.started_at >= %(as_of)s - make_interval(days => %(days)s)
      order by i.started_at desc limit %(limit)s
    params:
      line:  { type: int, min: 1, max: 3, required: true, description: "production line number" }
      days:  { type: int, min: 1, max: 90, default: 30 }
      limit: { type: int, min: 1, max: 200, default: 100 }
    returns: [id, machine_id, machine_type, failure_code, severity, status, started_at, resolved_at, downtime_min]
    id_column: id
  kpi_open_events: { agent: false, sql: "select count(*)::float8 as value from incidents where status = 'open' and started_at <= %(as_of)s" }
kpis:
  - { key: open_events, label: "Open incidents", query: kpi_open_events, format: int, better: lower }
  - { key: mttr, label: "MTTR (30d)", query: kpi_mttr_30d, format: "0.0", unit: "min", better: lower }
  - { key: top_failing, label: "Top failing machine", query: kpi_top_failing, format: int, display: label, better: lower }
charts:
  - { key: downtime_by_entity, title: "Downtime by machine (7d)", type: bar, query: downtime_by_machine, params: { days: 7 }, x: machine_id, y: [downtime_min] }
  - { key: signal_trend, title: "Capper vibration (24h)", type: line, query: signal_series, params: { entity_id: "CAP-301", signal: vibration_mm_s, hours: 24 }, x: ts, y: [value] }
entities:                # resolves [R:<id>] chips and bare ids to detail drawers
  - { name: incident, id_pattern: "^INC-\\d{4}$", detail_query: incident_detail, label_template: "{id} · {failure_code}" }
  - { name: machine,  id_pattern: "^[A-Z]{3}-\\d{3}$", detail_query: machine_detail, label_template: "{id} · {name}" }
realtime:
  subscribe: [kpi_snapshots, incidents, machines, documents, eval_results]
  feed: { table: incidents, title_template: "New incident {id} on {machine_id}", severity_column: severity }
  invalidate: { incidents: [kpis, charts], machines: [charts], kpi_snapshots: [charts] }
seed: { random_seed: 42 }
simulator: { interval_s: 5, scenarios: [line3_drift] }
forbidden_in_core: ["machine", "incident", "line 3", "capper", "filler", "conveyor", "MTTR"]
```

Rules enforced by the validator:
- SQL must start with `select` or `with`, contain no `;`, and use only placeholders declared in `params` plus the **reserved** `%(as_of)s`. The core injects `as_of` (it defaults to `now()`; evals and seed backfill pin it). The LLM can never set `as_of`.
- KPI queries return exactly one row with `value float8` and an optional `label text`.
- Chart and KPI entries may reference only queries that exist. `returns` must match the columns `EXPLAIN` reports, or the check fails.
- `tests/test_domain_isolation.py` greps `backend/app/**` and `frontend/src/**` for every `forbidden_in_core` term, case-insensitive with word boundaries. The test fails CI on any hit.

**Table-naming decision (ADR-07).** Core tables are generic (`documents`, `doc_chunks`, `kpi_snapshots`, `agent_runs`, `llm_cache`, `eval_runs`, `eval_results`). Domain tables are concrete (`machines`, `incidents`, `telemetry`, `failure_codes`), live only in the domain migration, and are referenced only by SQL in `domain.yaml` and by pack seed code. *Swap implication:* a new domain adds one migration that drops the old domain tables and creates its own (for example `vehicles`, `fault_events`, `dtc_codes`). Core migrations, core code and the frontend stay unchanged. We rejected a generic EAV model (`entities`/`events` with JSONB). It would make the SQL, charts and stats ugly and slow, and every Bosch engineer can read `incidents`.

## 7. Agent design (ai lane)

### 7.1 Graph

```
START -> plan -> tools -> gate --weak--> refuse -> END
                            \--ok--> draft -> critic --pass | give_up--> respond -> END
                                          ^          \--fail & iteration < max--> plan (with feedback)
plan --action=redraft--> draft      (planner may skip tools on a revision)
```

LangGraph `StateGraph(AgentState)` with conditional edges (`route_after_plan`, `route_after_gate`, `route_after_critic`), compiled once at startup. `recursion_limit=25`.

### 7.2 State

```python
class AgentState(TypedDict):
    run_id: str
    question: str
    history: list[ChatTurn]                          # last <=10 turns, client-supplied (stateless API)
    options: ChatOptions                             # critic on/off, fault_injection, deterministic
    iteration: int                                   # plan cycles, starts at 1
    plan: Plan | None
    steps: Annotated[list[ToolStep], operator.add]   # every tool call + result across iterations
    evidence: Evidence                               # chunks by S-ref, rows by record id, stats by K-ref, datasets by step id
    draft: str
    draft_version: int
    critic: CriticReport | None
    critic_feedback: str | None                      # human-readable mismatch list fed to the planner
    tool_calls_total: int
    final: FinalAnswer | None
```

### 7.3 Nodes

| Node | LLM? | What it does |
|---|---|---|
| `plan` | cheap, `complete_json(Plan)`, never streamed | Inputs: the question, history, tool schemas, agent-exposed query catalogue (name, description, params, `returns`), `planner_hints.md`, and the critic feedback on revisions. Output: `Plan{steps<=6, action: execute\|redraft, rationale}`. On invalid JSON it retries once with the validation error, then falls back to a single `search_docs(question)` step. |
| `tools` | no (embeddings only) | Topologically executes steps. Independent steps run under `asyncio.gather`. Each step has a 10 s timeout. It emits `tool_call`/`tool_result`, assigns refs (`S1..`, dataset ids, `K1..`), and enforces `max_tool_calls` (8). A failed step becomes an error result, not a crash. |
| `gate` | no | Refuses when retrieval is weak (no search, or max similarity < `min_similarity`) **and** no record rows came back. Otherwise it passes. |
| `refuse` | no | Streams `refusal.md` filled with the nearest sources (titles only). `final.refused=true`. |
| `draft` | main, `stream_text`, **the only node whose tokens reach the UI** | The evidence block lists `[S#]`, `[R:id]` and `[K#]` items. Rules: cite every claim, write quantities as digits, use only numbers present in the evidence, and name any number you lack. With `fault_injection` on draft v1, the K1 value shown to the drafter is multiplied by 1.5 (UI shows a "fault injected" badge). |
| `critic` | no | §7.4. If `options.critic=false`, it still computes the report (for scoring) but always routes to `respond`. |
| `respond` | no | Builds citations, data refs and stat refs from the markers actually used. Computes confidence (§7.5). Emits `final`. |

**Why plan-and-execute rather than ReAct tool calling (ADR-02):** the plan is one structured-output call, so it works the same on all three providers. The timeline shows the full plan up front. Independent tools run in parallel, which matters for the 3 s first-token target. Revisions are explicit.

### 7.4 Critic algorithm (deterministic)

1. **Normalise.** Strip fenced code. Collect markers with `\[S(\d+)\]`, `\[R:([^\]]+)\]` and `\[K(\d+)\]`, then remove them from the text.
2. **Validate refs.** Each `S#` must exist in `evidence.chunks`, each `R:id` in `evidence.rows`, each `K#` in `evidence.stats`. Any unknown ref goes to `invalid_refs`. If the draft contains numbers but no marker at all, it gets `missing_citations=true`.
3. **Extract numbers.** Regex `(?<![\w.\-])(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?(\s?%|\s?[a-zA-Z/°]+)?`. Skip:
   - tokens glued to letters or hyphens (identifiers like `CAP-301`, `INC-1042`, `v2`);
   - tokens matching any `entities[].id_pattern`;
   - Markdown list ordinals at line start (`1.`, `2)`);
   - section numbers after `section|§|chapter|step` (validated instead against the `heading_path` of cited chunks).

   ISO dates and times are extracted first and matched as dates (day precision) against date values in the evidence.
4. **Build the evidence pool.** It contains:
   - every numeric cell in every dataset (all iterations);
   - `row_count`s;
   - every stat value and group value;
   - every number appearing in retrieved chunk text (manual specs such as `7.1 mm/s`);
   - numbers in the user question.

   Derived forms are added: `x*100` for fractions in [0,1], `x/60` and `x*60` for columns or units named `*_min`/`min`/`h`.
5. **Match** each draft number `d` (shown with `k` decimals) against the pool. It is verified if some pool value `p` satisfies one of:
   - `round(p, k) == d`;
   - `|d - p| <= max(0.5 * 10^-k, 0.01 * |p|)` (1 % relative);
   - `|d - p| <= 0.05 * |p|` (5 %) when a hedge word (`about|approximately|roughly|~|nearly|around|over|under`) precedes `d` within 2 tokens.

   Anything else goes to `mismatches[{value, context (±40 chars), closest_pool_value, closest_ref}]`.
6. **Verdict.** `pass` if mismatches, `invalid_refs` and `missing_citations` are all empty or false, else `fail`.
7. **Action.**
   - `pass` → `accept`;
   - `fail` and `iteration < max_iterations` → `replan`. The feedback reads, for example, "Unsupported: '186 min' (closest K1=124.0). Either call a tool that produces it or use the evidence value."
   - `fail` at the limit → `give_up`: deliver the answer marked unverified, with mismatched numbers flagged in the UI and confidence capped.

Arithmetic the drafter does itself (differences, ratios) will not be in the pool. That is intentional: the planner must call `compute_stats` (`delta_pct`, `share`) so that every number has provenance. The critic does not check non-numeric claims. A cheap-LLM support check is an L3 stretch (OPEN QUESTION 5).

### 7.5 Confidence (computed, never self-reported)

```
r = clamp((s_bar - min_sim) / (strong_sim - min_sim), 0, 1)
    s_bar = mean similarity of chunks cited in the final answer (none cited: top-3 retrieved; no search: n/a)
d = 1.0 if record rows were returned AND >= 1 [R:]/[K] marker is cited
    0.5 if rows were returned but none cited
    0.0 if every query_records step returned 0 rows
    n/a if no query_records step ran
c = (verified_numbers / max(1, total_numbers)) * (1 if no invalid_refs else 0) * (0.8 if missing_citations else 1)
raw = weighted mean over applicable components, weights r 0.35, d 0.25, c 0.40 (re-normalised when a component is n/a)
score = raw * 0.9^(revisions)          ; revisions = draft_version - 1
if final verdict = fail: score = min(score, 0.35)
band: high >= 0.75, medium >= 0.50, low < 0.50 ; refused -> score 0, band "low"
```

The UI shows the band as a badge, with a popover listing each component and an `explanation` string, for example "3/3 numbers verified · sources 0.81 avg similarity · 1 revision".

### 7.6 Guards

`max_iterations=3` plan cycles. `max_tool_calls=8` per run. Max 6 steps per plan. Per-tool timeout 10 s. Per-LLM-call timeout 30 s with 2 retries (exponential backoff on 429/5xx). Whole-run timeout 90 s. Row cap 200 per query, and the drafter sees at most 40 rows per dataset (summarised plus `row_count`). Each query runs in a `READ ONLY` transaction with `SET LOCAL statement_timeout='3s'`. LangGraph `recursion_limit=25` is the last-resort backstop.

### 7.7 Streaming pipeline

- Nodes call `get_stream_writer()` and emit typed dicts (`agent/events.py`): `node_start`, `plan`, `tool_call`, `tool_result`, `token`, `draft_reset`, `critic`, `final`. Node end comes from `updates` chunks, which carry `duration_ms` from state timestamps.
- The thin LLM client is not a LangChain chat model, so `messages` mode yields nothing. We keep it in `stream_mode` (as approved) so a LangChain model could be dropped in later. Tokens reach the UI **only** because the `draft` node passes `emit=True` to `stream_text`. Planner, critic and structured-output calls cannot leak tokens: they use `complete_json`, which never emits.
- `api/sse.py` maps each event to `event: <type>`, `id: <seq>`, `data: <json>`. It sends a `: ping` comment every 15 s. It wraps the generator: an exception produces an `error` event, then `done{status:"error"}`. A client disconnect (`request.is_disconnected()` polled every 0.5 s, or `CancelledError`) cancels the graph task and stores `agent_runs.status='cancelled'`.
- Latency budget for the 3 s p50 first token: plan 0.8-1.5 s (cheap model), parallel tools 0.3-0.6 s, draft TTFT 0.5-0.8 s. `run_start` and `node_start(plan)` arrive in under 100 ms, so the UI is never idle.

### 7.8 Modes

`mode=direct` (L0) streams straight from the LLM. `mode=rag` (L1) runs search, threshold, cited answer, retrieval-only confidence. `mode=agent` (L2+) is the graph. The server default is the highest implemented mode. Evals call the graph in-process.

## 8. LLM client, caches and DEMO_MODE (ai lane)

- **Interface** (API.md §10): `stream_text(messages, tier, purpose, emit)`, `complete_json(messages, schema, tier, purpose)`, `Embedder.embed(texts, task)`. Providers:
  - `gemini.py` (`google-genai`, `response_schema` for JSON);
  - `anthropic.py` (forced tool-use with `input_schema` for JSON);
  - `openai.py` (`response_format` json_schema).

  `tier` maps to `LLM_MODEL` / `LLM_MODEL_CHEAP`. Explicit model IDs only.
- **Call-level cache (`llm_cache` table).** The key is `sha256(provider|model|purpose|prompt_version|canonical_json(messages, schema, temperature))`. Modes are set by `LLM_CACHE=off|read|read_write`. Evals always use `read_write`, so a re-run after a 429 resumes for free. Chat defaults to `off`, because live is the point. A cached stream replays in roughly 20-char chunks at about 15 ms intervals.
- **Run-level demo recordings (`domain/<id>/demo/recordings.jsonl`).** `app.cli demo-record` runs each question in `demo/questions.yaml` live and writes the full event sequence (with relative timings) keyed by the normalised question (lower-case, whitespace and punctuation collapsed). The recordings are loaded into memory at startup and committed to git.
  - `DEMO_MODE=true`: a scripted question replays its recording first (badge "replay"). Any other question runs live.
  - `DEMO_MODE=false` (default): the run is live. If the LLM fails (429, 5xx, timeout) **before the first token** and a recording exists, the API emits `notice` ("live LLM unavailable, replaying recorded run") and replays.
  - Run-level replay, rather than the call-level cache, is used for the demo because the simulator changes the tool outputs, and that changes the prompts and breaks exact-key cache hits.
- **Accepted limitation:** if venue Wi-Fi dies completely, Supabase cloud is also unreachable, so there is no full offline mode (the user decided against one). Last resort: a phone hotspot, then the screen recording made in MZ.

## 9. Ingestion (backend lane)

1. `POST /api/documents` validates synchronously:
   - 1-5 files;
   - extension `.pdf/.md/.txt`;
   - size ≤ 10 MB (413), counted while streaming to a temp file;
   - `%PDF-` magic bytes for PDFs;
   - UTF-8 decode for text;
   - sha256 dedup (409).

   It inserts `documents(status='processing')`, returns 202 and schedules a `BackgroundTasks` job.
2. **Extract.** pypdf runs `page.extract_text()` per page in `asyncio.to_thread`. MD and TXT are treated as a single page (`page = null`). Average text under 50 chars per page fails with `no_extractable_text` (scanned PDF, no OCR).
3. **Split.**
   - Markdown: our own heading-aware splitter tracks the `#..####` path.
   - PDF: headings are detected by `^\d+(\.\d+)*\s+[A-Z]` and ALL-CAPS lines, or from `reader.outline` if present.
   - Chunking packs paragraphs, then sentences, to 800-1000 chars with ~120 char overlap, and never crosses a page boundary. Metadata is `{doc_id, page, heading_path, chunk_idx}`.
4. **Embed.** The text sent is `"{doc_title} > {heading_path joined ' > '}\n\n{content}"`. Batches of 100 use `RETRIEVAL_DOCUMENT`, `output_dimensionality=1536`, and are L2-normalised.
5. **Insert** chunks in one transaction. Set `status='ready'` and `chunk_count`. On error, set `status='failed'` with the error message. The frontend polls until the status is final (L1); in L3, Realtime on `documents` replaces polling.
6. Run `app.cli reembed --model <id>` after changing `EMBEDDING_MODEL`. Search always filters `embedding_model = settings.EMBEDDING_MODEL`.

## 10. Live dashboard (data + frontend lanes)

- The simulator is `uv run python -m app.cli simulate [--scenario line3_drift] [--interval 5]`. Every tick it calls the pack's `tick()`, which inserts about 10 rows (roughly 2 rows/s, inside the 1-5 rows/s guidance). It then runs `live/kpi_refresh.py`: every KPI query with `as_of=now()`, inserted as `kpi_snapshots` rows.
- The scenario `line3_drift` ramps `CAP-301` vibration and pressure over about 60 s and then opens an incident. That gives a scripted live moment for the demo.
- The browser subscribes (supabase-js, anon key) to `realtime.subscribe` tables:
  - `kpi_snapshots` INSERT updates a card in place (motion number tween);
  - the `feed` table produces a toast plus a feed row;
  - `invalidate` maps the change to TanStack Query key invalidation, throttled to 2 s.
- Telemetry is not published to Realtime (volume). Charts refetch on invalidation instead.

## 11. Evals (ai lane)

- Run from the CLI with `uv run python -m app.cli eval --variants critic_on,critic_off [--cases id,..] [--concurrency 2]`, or from the API with `POST /api/evals/runs`, which launches the same runner as an asyncio task. Only one eval batch runs at a time (409 otherwise).
- Each case runs through the in-process graph with `deterministic=true` (temperature 0) and `LLM_CACHE=read_write`. Results stream into `eval_results`, so the page updates live over Realtime.
- **Oracle numbers.** Expected numbers are not hard-coded. They are computed at eval time by running allow-listed queries (`oracle` in the golden case), so the evals stay correct while the simulator adds rows and time passes.
- **Metrics per case:**
  - `tool_choice`: expected tools ⊆ called tools;
  - `citation_hit`: any expected `doc_slug#section` prefix is cited;
  - `numeric_accuracy`: fraction of oracle numbers found within tolerance;
  - `groundedness`: critic verified ratio;
  - `refusal_correct`;
  - `must_mention` keywords.

  A case passes when every applicable metric meets its threshold (DATA.md §6). The headline is `pass_rate` per variant, shown side by side as "critic on vs off".

## 11a. Testing strategy

- Unit and API tests use `FakeLLM` (scripted plans, drafts and JSON) and `FakeEmbedder` (hash-seeded deterministic vectors), wired in through FastAPI dependency overrides. The repositories are behind small interfaces, with in-memory fakes for the API tests. This covers every endpoint without network access.
- Tests marked `@pytest.mark.db` run against `DATABASE_URL_TEST` when it is set. CI provides it with a `pgvector/pgvector:pg17` service plus an init script that creates `anon`, `authenticated` and the `supabase_realtime` publication, so the Supabase migrations apply unchanged. Locally, these tests are skipped unless the variable is set.
- Critic and confidence get table-driven unit tests (heavy coverage: they are the trust story).

## 12. Configuration (env)

**Rule: every non-secret variable has a default in `backend/app/config.py` (pydantic-settings), so `backend/.env` only needs the secrets plus `DATABASE_URL`.** `backend/.env.example` is kept in sync and lists the non-secret variables as commented-out overrides.
- **Secrets (in `.env`):** `DATABASE_URL` (shared pooler, session mode :5432, user `postgres.<ref>`), `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`
- **Defaults in `config.py` (override only when needed):** `DOMAIN=manufacturing`, `LLM_PROVIDER=gemini`, `LLM_MODEL=gemini-3.8-flash`, `LLM_MODEL_CHEAP=gemini-3.5-flash-lite`, `EMBEDDING_MODEL=gemini-embedding-001`, `EMBEDDING_DIM=1536`, `DEMO_MODE=false`, `LLM_CACHE=off`, `CORS_ORIGINS=http://localhost:5173`, `ALLOW_FAULT_INJECTION=false`, `LOG_LEVEL=INFO`
- `OPENAI_API_KEY` is only needed if the stretch OpenAI provider is built.

`SUPABASE_URL` and `SUPABASE_SERVICE_KEY` are **dropped**: the backend does not use supabase-py, and the service key is removed from `.env.example` to shrink the secret surface. The frontend needs `VITE_API_URL` (default `http://localhost:8000`), `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY` (publishable, not secret).

---|---|---|---|---|
| **L0** vertical slice | uv + FastAPI app, settings, psycopg pool, `GET /health`, migration `core_base` (vector ext, `llm_cache`, `agent_runs`), minimal domain loader (branding, persona, suggested questions) + `GET /api/domain`, LLM client (Gemini + Anthropic `stream_text`), `llm_cache` + `DEMO_MODE` (call-level cache in `direct` mode), `POST /api/chat` SSE (`run_start`/`token`/`final`/`error`/`done`), React shell (sidebar, top bar, dark theme, branding), copilot panel streaming with loading, empty and error states, API tests with FakeLLM | `/health` shows db ok. All tables exist and the anon GRANTs work. A question streams tokens in the panel. Switching `LLM_PROVIDER` to anthropic works after a restart. A second identical question with `DEMO_MODE=true` is served from cache (badge shown). `pytest`, `ruff`, `tsc` green. | **6 h** (backend scaffold 1, all migrations 1, LLM client + cache 1.5, chat SSE 0.5, frontend shell + panel 1.5, tests 0.5) | `demo-safe-l0` |
| **L1** RAG | Ingestion (tables already exist from L0) pipeline + embedder, documents endpoints + chunk viewer, `search_docs`, `mode=rag` with `[S#]` citations, threshold refusal and retrieval confidence, Documents page, citation chips and source drawer, 4 synthetic manuals (one as PDF) ingested by `app.cli ingest` | Upload a PDF, watch status go processing to ready with a chunk count, ask about it, and get an answer with clickable citations. An off-topic question gets a refusal. | **7 h** | `demo-safe-l1` |
| **L2** Agent + critic | Pack `seed.py` (domain tables already exist from L0) (machines, incidents, failure codes; telemetry ramps can wait for L3a), full `domain.yaml` query allow-list + `check-domain`, `query_records` + `compute_stats`, the LangGraph graph (plan, tools, gate, draft, critic, respond, refuse), critic + confidence with table tests, all SSE step events, `agent_runs` trace + `GET /api/runs/{id}`, timeline UI, R/K chips + record drawer (`GET /api/refs/{id}`), confidence badge with breakdown, fault injection, `test_domain_isolation.py` | The core question shows plan, then search, query and stats in parallel, then the draft, then critic ✓, then the final answer with S/R/K chips and a "high" badge. With fault injection on, the critic catches the wrong number, the timeline loops, and draft v2 is correct. | **10 h** | `demo-safe-l2` |
| **L3a** Live dashboard | Telemetry seed with degradation ramps (≥ 2 h before each incident), `kpi_snapshots` (table from L0), KPI refresher + backfill, `GET /api/kpis`, `/api/charts/*`, simulator CLI + `line3_drift` scenario, dashboard (cards with sparkline and delta, 2-3 charts, live feed toasts), Realtime hooks, Documents status over Realtime | With the simulator running, KPI cards tick and a new-incident toast appears. Charts refresh. The copilot answer cites the new incident. | **7 h** | `demo-safe-l3a` |
| **L3b** Evals | Tables from L0, **12 golden cases** with oracles, scoring, CLI runner with resume-from-cache, `POST/GET /api/evals/*`, Evals page (run button, live progress, metric bars, critic on vs off, case drill-down linking to the run trace), `app.cli demo-record` + recordings | `app.cli eval --variants critic_on,critic_off` completes. The Evals page shows both variants side by side, and a case links to its trace. | **6 h** | `demo-safe-l3` |
| **MZ** hardening (lean) | README (≤ 5 run commands + Mermaid), GH Actions (ruff, pytest incl. pgvector service, tsc, isolation grep), `app.cli seed --reset` end-to-end, verified replay path (kill the network to the LLM and confirm replay), `docs/DEMO_SCRIPT.md`, `docs/SWAP_DOMAIN.md` + timed rehearsal swap to a throwaway pack, screen-recorded backup demo. *Stretch:* docker-compose (backend + frontend; DB stays cloud), 390 px pass, OpenAI provider, deployed backup (Render + Vercel), cheap-LLM claim-support critic, Langfuse. | A fresh clone runs in ≤ 5 commands. CI is green. The swap rehearsal took under 1 hour. | **4 h** lean (+ stretch) | `demo-safe-mz` |

**Build target (approved 2026-12-02):** about 40 h of design scope, but only L0 + L1 + L2 (about 23 h) tonight and L3a + L3b + lean MZ (about 17 h) on Dec 3. **Dec 4-6 are reserved** (mock hackathon, interviews). Tonight: L0 attended (the human is present for all migrations), then L1 and L2 as a night shift, so L0 must leave nothing that needs a human, such as a migration. Dec 3: L3a, L3b, lean MZ.
**Pre-applied cuts (now stretch):** OpenAI provider, deployed backup, docker-compose, the 390 px pass. **Further cut order if behind** (last cut first): Documents Realtime (keep polling), fault injection (the evals on/off view still shows the critic), critic_off variant. Never cut: the critic, confidence, refusal, the isolation test, `demo-safe` tags.

## 16. Risks and mitigations

| # | Risk | Mitigation |
|---|---|---|
| 1 | **Live demo flakiness:** first token over 3 s, an LLM wobble, or the core question answered badly on stage | Parallel tools and a cheap planner, with step events in under 100 ms. Temperature 0.2 and prompt rules for the draft. The core question is a golden case run nightly. Recordings replay automatically on LLM failure before the first token. Rehearse with the demo provider (Claude) on Dec 6. |
| 2 | **Quotas and budget:** unknown Gemini free-tier limits (429 during evals), and about $5 each for Claude and OpenAI | `llm_cache` read_write for evals (resumable). Concurrency 2 with backoff. The cheap tier for the planner. The critic is code (zero tokens). Develop on Gemini and spend Claude only on recordings and rehearsal. Check the AI Studio quota page before L3b. |
| 3 | **Scope:** about 40 h of design scope, with only L0-L2 tonight and L3-MZ on Dec 3 (Dec 4-6 reserved), and L2 the riskiest | Layer tags plus a cut order. The API.md contract lets frontend and backend move in parallel (and lets teammates join on Dec 7). The critic has a strict scope: numbers and refs only. The second domain pack is skipped. |
| 4 | Swappability leaks, so the Dec 7 re-skin takes longer than 1 h | The isolation grep test in CI from L2. `domain.yaml` drives the UI. A timed swap rehearsal in MZ. |
| 5 | Supabase: free project pauses, IPv6-only direct host, the 2026 GRANT change | Pooler session string. `/health` and the seed command touch the DB daily. GRANT template in every migration (DATA.md §3). |
| 6 | Similarity thresholds miscalibrated for gemini-embedding-001 | Thresholds live in `domain.yaml`. Calibrate from the similarity distribution of golden cases in L1 (refusal cases versus answerable ones). |

## 17. Open questions: resolved 2026-12-02

1. **Dependencies: approved.** Backend `pyyaml`, `pydantic-settings`; frontend `react-router-dom`, `react-markdown`, `remark-gfm`.
2. **Migrations: Supabase MCP `apply_migration`, no supabase CLI.** L0 writes and applies all migrations while the human is present; each is also kept as a file in `supabase/migrations/` (ADR-18).
3. **Env vars: approved**, with defaults in `config.py` and `SUPABASE_SERVICE_KEY` dropped (§12).
4. **Fault injection: yes**, visibly labelled in the UI, off by default (`ALLOW_FAULT_INJECTION=false`).
5. **Non-numeric claim check: stays stretch.**
6. **Anthropic structured output:** forced tool-use; check native structured output at L2.

## 18. Onboarding (Dec 7 teammates)

Read: PROBLEM.md §1 → this file §2-3 → API.md §1-2 (types). Then by lane:
- **frontend:** `frontend/src/api/types.ts` and `hooks/useChatStream.ts`.
- **ai:** `backend/app/agent/graph.py` and `agent/critic/`.
- **backend:** `backend/app/api/` and `db/repos/`.
- **data:** `domain/<id>/` and DATA.md.

Re-skinning: `docs/SWAP_DOMAIN.md` (MZ).
