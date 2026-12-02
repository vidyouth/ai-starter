# API contract

The frontend and backend build against this contract in parallel. **Contract changes land here first, then on both sides** (project rule). Base URL: `VITE_API_URL` (default `http://localhost:8000`). Every app route is under `/api`, except `GET /health`. JSON uses snake_case on both sides (no casing transform). Timestamps are ISO-8601 UTC strings.

- TS types live in `frontend/src/api/types.ts` and mirror §2 verbatim.
- Pydantic models live in `backend/app/api/schemas.py`, `backend/app/tools/schemas.py` and `backend/app/agent/events.py`. Each Pydantic model has the **same name** as its TS interface (mapping in §11).

## 1. Conventions

- **Errors.** Every non-2xx JSON response uses the `ApiError` envelope. FastAPI's 422 is re-wrapped as `validation_error`, with `details.fields`.
- **SSE.** `POST /api/chat` returns `text/event-stream`. Frames look like `event: <type>\nid: <seq>\ndata: <json>\n\n`. A `: ping` comment is sent every 15 s. Headers: `Cache-Control: no-cache`, `X-Accel-Buffering: no`. The browser uses `fetch` with a ReadableStream parser (`src/api/sse.ts`), not `EventSource`, because EventSource cannot POST.
- **IDs.** Core IDs are UUIDs. Domain record IDs are human-readable text (`INC-1042`, `CAP-301`).
- **Evidence markers** in answer markdown:
  - `[S<n>]`: document chunk citation;
  - `[R:<record_id>]`: data record;
  - `[K<n>]`: computed stat.

  The frontend renders each as a chip (`src/lib/markers.ts`).
- **Auth.** None today. Every route depends on `get_current_user()`, which returns `None`. The seam is described in ARCHITECTURE §13.

## 2. Shared types (TypeScript, mirrored as Pydantic)

```ts
// ---------- common ----------
export type UUID = string;
export type ISODateTime = string;
export type JsonScalar = string | number | boolean | null;

export type ErrorCode =
  | "validation_error" | "not_found" | "file_too_large" | "unsupported_type" | "invalid_file"
  | "too_many_files" | "duplicate_document" | "query_not_allowed" | "llm_unavailable"
  | "db_unavailable" | "eval_already_running" | "internal_error";

export interface ApiError {
  error: { code: ErrorCode; message: string; details?: Record<string, unknown> };
}

export type LlmProvider = "gemini" | "anthropic" | "openai";
export interface Usage { input_tokens: number; output_tokens: number; llm_calls: number; cached_calls: number }

// ---------- health / domain ----------
export interface HealthResponse {
  status: "ok" | "degraded";
  version: string;                         // git sha or package version
  db: { ok: boolean; latency_ms: number | null; error: string | null };
  llm: { provider: LlmProvider; model: string; model_cheap: string };
  embedding: { model: string; dim: number };
  domain: string;
  demo_mode: boolean;
  recordings: number;                      // loaded demo recordings
  max_mode: ChatMode;                      // highest implemented mode (layer indicator)
}

export interface Branding { app_name: string; tagline: string; accent: string; icon: string }
export type KpiFormat = "int" | "0.0" | "0.00" | "pct";
export interface KpiSpec { key: string; label: string; unit: string | null; format: KpiFormat; better: "lower" | "higher"; display: "value" | "label" }
export interface ChartSpec { key: string; title: string; type: "line" | "bar" | "area"; x: string; y: string[]; series_by: string | null }
export interface EntitySpec { name: string; id_pattern: string; label_template: string }
export interface RealtimeSpec {
  subscribe: string[];                                   // table names
  feed: { table: string; title_template: string; severity_column: string | null } | null;
  invalidate: Record<string, Array<"kpis" | "charts" | "documents" | "evals">>;
}
export interface DomainPublic {
  id: string; version: number; branding: Branding; vocabulary: Record<string, string>;
  suggested_questions: string[]; kpis: KpiSpec[]; charts: ChartSpec[]; entities: EntitySpec[];
  realtime: RealtimeSpec;
  agent: { min_similarity: number; strong_similarity: number; max_iterations: number };
}

// ---------- chat ----------
export type ChatMode = "direct" | "rag" | "agent";
export interface ChatTurn { role: "user" | "assistant"; content: string }
export interface ChatOptions {
  critic?: boolean;            // default true; false = observe-only (evals "critic_off")
  fault_injection?: boolean;   // default false; 403-equivalent error event unless ALLOW_FAULT_INJECTION
  deterministic?: boolean;     // default false; temperature 0
}
export interface ChatRequest {
  message: string;             // 1..2000 chars
  history?: ChatTurn[];        // max 10 turns, each content <= 4000 chars
  mode?: ChatMode;             // default: server max_mode
  options?: ChatOptions;
}

export type NodeName = "plan" | "tools" | "gate" | "draft" | "critic" | "respond" | "refuse";
export type ToolName = "search_docs" | "query_records" | "compute_stats";

export interface Citation {
  ref: string;                 // "S1"
  chunk_id: UUID; doc_id: UUID; doc_title: string; doc_slug: string;
  page: number | null; heading_path: string[]; excerpt: string;  // excerpt <= 400 chars
  similarity: number;          // cosine similarity 0..1
}
export interface DataRef {
  ref: string;                 // "R:INC-1042"
  record_id: string; entity: string | null; label: string;
  dataset: string;             // plan step id that produced it, e.g. "q1"
  fields: Record<string, JsonScalar>;
}
export interface StatGroup { key: string; value: number; n: number }
export interface StatRef {
  ref: string;                 // "K1"
  op: StatOp; dataset: string; column: string | null; group_by: string | null;
  value: number | null; groups: StatGroup[] | null; n: number; unit: string | null; description: string;
}
export interface ConfidenceComponents { retrieval: number | null; data: number | null; critic: number | null }
export interface Confidence {
  score: number;               // 0..1
  band: "high" | "medium" | "low";
  components: ConfidenceComponents;
  revisions: number;
  unverified_cap: boolean;
  explanation: string;         // "3/3 numbers verified · sources 0.81 avg similarity · 1 revision"
}
export interface NumberMismatch { value: string; context: string; closest_value: number | null; closest_ref: string | null }
export interface CriticReport {
  iteration: number; verdict: "pass" | "fail";
  numbers_checked: number; numbers_verified: number;
  mismatches: NumberMismatch[]; invalid_refs: string[]; missing_citations: boolean;
  action: "accept" | "replan" | "give_up";
  enforced: boolean;           // false when options.critic=false (observe-only)
}

// ---------- SSE event payloads (event name = key of SseEventMap) ----------
interface SseBase { run_id: UUID; seq: number; ts: ISODateTime }
export interface RunStartEvent extends SseBase {
  mode: ChatMode; provider: LlmProvider; model: string; model_cheap: string;
  demo_replay: boolean; fault_injection: boolean;
}
export interface NodeStartEvent extends SseBase { node: NodeName; iteration: number }
export interface NodeEndEvent extends SseBase { node: NodeName; iteration: number; duration_ms: number }
export interface PlanEvent extends SseBase { iteration: number; plan: Plan }
export interface ToolCallEvent extends SseBase {
  iteration: number; step_id: string; tool: ToolName;
  args: SearchDocsArgs | QueryRecordsArgs | ComputeStatsArgs;
}
export interface ToolResultEvent extends SseBase {
  iteration: number; step_id: string; tool: ToolName; ok: boolean; duration_ms: number;
  summary: string;             // "6 chunks, max sim 0.83" / "37 rows" / "mean downtime_min = 124.0"
  refs: string[];              // refs produced: ["S1".."S6"] / ["R:INC-1042", ...] / ["K1"]
  preview: SearchDocsResult | QueryRecordsResult | ComputeStatsResult | null; // rows truncated to 10
  error: string | null;
}
export interface TokenEvent extends SseBase { text: string; draft_version: number }
export interface DraftResetEvent extends SseBase { draft_version: number; reason: string }  // new version number
export interface CriticEvent extends SseBase { report: CriticReport }
export interface NoticeEvent extends SseBase { level: "info" | "warning"; code: "replay_fallback" | "cache_hit" | "fault_injected" | "give_up"; message: string }
export interface FinalEvent extends SseBase {
  answer: string;              // full markdown incl. markers (authoritative; replaces streamed text)
  refused: boolean; refusal_reason: "weak_evidence" | "out_of_scope" | null;
  citations: Citation[]; data_refs: DataRef[]; stats: StatRef[];
  confidence: Confidence | null;          // null in mode=direct
  critic: CriticReport | null;            // last report
  iterations: number; latency_ms: number; first_token_ms: number | null;
  demo_replay: boolean; usage: Usage;
}
export type StreamErrorCode = "llm_rate_limited" | "llm_error" | "llm_timeout" | "tool_error" | "run_timeout" | "forbidden_option" | "internal_error";
export interface ErrorEvent extends SseBase { code: StreamErrorCode; message: string; retryable: boolean; node: NodeName | null }
export interface DoneEvent extends SseBase { status: "ok" | "error" | "cancelled" }

export interface SseEventMap {
  run_start: RunStartEvent; node_start: NodeStartEvent; node_end: NodeEndEvent; plan: PlanEvent;
  tool_call: ToolCallEvent; tool_result: ToolResultEvent; token: TokenEvent; draft_reset: DraftResetEvent;
  critic: CriticEvent; notice: NoticeEvent; final: FinalEvent; error: ErrorEvent; done: DoneEvent;
}
export type SseEventName = keyof SseEventMap;

// ---------- tools (§9) ----------
export interface SearchDocsArgs { query: string; k?: number; doc_ids?: UUID[] }          // query 3..500, k 1..10 (default 6)
export interface RetrievedChunk {
  ref: string; chunk_id: UUID; doc_id: UUID; doc_title: string; doc_slug: string;
  page: number | null; heading_path: string[]; content: string; similarity: number;
}
export interface SearchDocsResult { chunks: RetrievedChunk[]; max_similarity: number | null; dropped_below_threshold: number }

export interface QueryRecordsArgs { query_name: string; params: Record<string, string | number | boolean> }
export interface QueryRecordsResult {
  dataset: string;             // = plan step id
  query_name: string; columns: string[]; rows: Record<string, JsonScalar>[];
  row_count: number; truncated: boolean; id_column: string | null;
}

export type StatOp = "count" | "sum" | "mean" | "median" | "min" | "max" | "p90" | "share" | "rate_per_day" | "trend" | "delta_pct";
export interface ComputeStatsArgs {
  dataset: string;             // step id of a query_records step in the same or an earlier plan
  op: StatOp;
  column?: string;             // required for sum/mean/median/min/max/p90/trend/delta_pct
  group_by?: string;           // allowed with count/sum/mean/median/share
  time_column?: string;        // required for rate_per_day/trend/delta_pct
  top_n?: number;              // 1..20, groups sorted desc
  window_days?: number;        // delta_pct: last N days vs previous N days (1..90)
}
export interface ComputeStatsResult extends StatRef {}

export interface PlanStep { id: string; tool: ToolName; args: SearchDocsArgs | QueryRecordsArgs | ComputeStatsArgs; depends_on: string[] }
export interface Plan { action: "execute" | "redraft"; steps: PlanStep[]; rationale: string }  // steps <= 6, id ^[a-z][a-z0-9_]{0,15}$

// ---------- runs ----------
export interface RunSummary {
  id: UUID; created_at: ISODateTime; question: string; mode: ChatMode; status: "ok" | "error" | "cancelled";
  refused: boolean; confidence_band: Confidence["band"] | null; critic_verdict: "pass" | "fail" | null;
  iterations: number; latency_ms: number | null; source: "chat" | "eval";
}
export interface RunDetail extends RunSummary {
  answer: string | null; final: FinalEvent | null;
  events: Array<{ event: SseEventName; data: unknown }>;   // full trace minus token events
}

// ---------- documents ----------
export type DocStatus = "processing" | "ready" | "failed";
export interface DocumentOut {
  id: UUID; title: string; slug: string; filename: string; mime_type: string; size_bytes: number;
  status: DocStatus; error: string | null; page_count: number | null; chunk_count: number;
  source: "seed" | "upload"; embedding_model: string; created_at: ISODateTime; updated_at: ISODateTime;
}
export interface DocumentList { items: DocumentOut[] }
export interface UploadRejection { filename: string; code: ErrorCode; message: string }
export interface UploadResponse { accepted: DocumentOut[]; rejected: UploadRejection[] }
export interface ChunkOut {
  id: UUID; doc_id: UUID; doc_title: string; chunk_idx: number; page: number | null;
  heading_path: string[]; content: string; char_count: number;
}
export interface ChunkList { items: ChunkOut[]; total: number }

// ---------- dashboard ----------
export interface SparkPoint { ts: ISODateTime; value: number }
export interface KpiValue extends KpiSpec {
  value: number | null; label_value: string | null;
  delta_24h: number | null;    // absolute change vs snapshot ~24h ago
  sparkline: SparkPoint[];     // last 48 snapshots
  as_of: ISODateTime | null;
}
export interface KpiList { items: KpiValue[] }
export interface ChartData extends ChartSpec { rows: Record<string, JsonScalar>[]; as_of: ISODateTime }
export interface ChartList { items: ChartData[] }

// ---------- records / refs ----------
export interface ParamSpec { name: string; type: "int" | "float" | "str" | "bool" | "date"; required: boolean; default: JsonScalar; min: number | null; max: number | null; enum: JsonScalar[] | null; description: string | null }
export interface RecordQueryInfo { name: string; description: string; agent: boolean; params: ParamSpec[]; returns: string[] }
export interface RecordQueryRequest { params: Record<string, string | number | boolean> }
export interface RecordDetail { ref: string; entity: string; label: string; fields: Record<string, JsonScalar> }

// ---------- evals ----------
export type EvalVariant = "critic_on" | "critic_off";
export interface GoldenCase { id: string; question: string; tags: string[]; expect: Record<string, unknown> } // full schema: DATA.md §6
export interface GoldenSet { version: string; items: GoldenCase[] }   // version = sha256 of the JSONL file
export interface EvalRunCreate { variants?: EvalVariant[]; case_ids?: string[]; concurrency?: number; use_cache?: boolean } // defaults ["critic_on"], all, 2 (1..4), true
export interface EvalMetrics {
  pass_rate: number; tool_choice: number | null; citation_hit: number | null; numeric_accuracy: number | null;
  groundedness: number | null; refusal_correct: number | null; must_mention: number | null;
  mean_latency_ms: number | null; p50_first_token_ms: number | null;
}
export interface EvalRunOut {
  id: UUID; batch_id: UUID; variant: EvalVariant; status: "queued" | "running" | "done" | "failed";
  provider: LlmProvider; model: string; model_cheap: string; golden_version: string;
  total: number; completed: number; passed: number; metrics: EvalMetrics | null;
  started_at: ISODateTime | null; finished_at: ISODateTime | null; error: string | null;
}
export interface EvalBatchOut { batch_id: UUID; runs: EvalRunOut[] }
export interface EvalCaseScores {
  tool_choice: number | null; citation_hit: number | null; numeric_accuracy: number | null;
  groundedness: number | null; refusal_correct: number | null; must_mention: number | null;
}
export interface EvalCaseResult {
  case_id: string; question: string; passed: boolean; scores: EvalCaseScores;
  answer: string | null; refused: boolean; confidence: number | null; latency_ms: number | null;
  agent_run_id: UUID | null; error: string | null;
}
export interface EvalRunDetail { run: EvalRunOut; results: EvalCaseResult[] }
```

## 3. Endpoint index

| # | Method | Path | Req | 2xx response | Errors | Layer |
|---|---|---|---|---|---|---|
| 1 | GET | `/health` | - | 200 `HealthResponse` | - (always 200; `status=degraded` if the DB is down) | L0 |
| 2 | GET | `/api/domain` | - | 200 `DomainPublic` | - | L0 |
| 3 | POST | `/api/chat` | `ChatRequest` | 200 SSE stream (§4) | 422, 503 `llm_unavailable` (provider misconfigured, pre-stream) | L0 (direct), L1 (rag), L2 (agent) |
| 4 | GET | `/api/runs?limit=20&source=chat` | - | 200 `RunSummary[]` | 422 | L2 |
| 5 | GET | `/api/runs/{run_id}` | - | 200 `RunDetail` | 404 | L2 |
| 6 | GET | `/api/documents` | - | 200 `DocumentList` (newest first) | - | L1 |
| 7 | POST | `/api/documents` | multipart `files` (1..5) | 202 `UploadResponse` | 400 `too_many_files`/`invalid_file`, 413 `file_too_large`, 415 `unsupported_type`, 409 `duplicate_document` (only when **all** files are rejected: status of the first rejection) | L1 |
| 8 | GET | `/api/documents/{doc_id}` | - | 200 `DocumentOut` | 404 | L1 |
| 9 | DELETE | `/api/documents/{doc_id}` | - | 204 (chunks cascade) | 404 | L1 |
| 10 | GET | `/api/documents/{doc_id}/chunks?offset=0&limit=50` | - | 200 `ChunkList` | 404, 422 | L1 |
| 11 | GET | `/api/chunks/{chunk_id}` | - | 200 `ChunkOut` | 404 | L1 |
| 12 | GET | `/api/kpis` | - | 200 `KpiList` | 503 `db_unavailable` | L3a |
| 13 | GET | `/api/charts` | - | 200 `ChartList` (all charts, default params) | 503 | L3a |
| 14 | GET | `/api/charts/{chart_key}` | query params override chart params (validated) | 200 `ChartData` | 404, 422 | L3a |
| 15 | GET | `/api/records/queries` | - | 200 `RecordQueryInfo[]` (no SQL) | - | L2 |
| 16 | POST | `/api/records/{query_name}` | `RecordQueryRequest` | 200 `QueryRecordsResult` (`dataset="api"`) | 404 `query_not_allowed`, 422 | L2 |
| 17 | GET | `/api/refs/{ref_id}` | - | 200 `RecordDetail` (entity resolved via `id_pattern`, then `detail_query`) | 404 | L2 |
| 18 | GET | `/api/evals/cases` | - | 200 `GoldenSet` | - | L3b |
| 19 | POST | `/api/evals/runs` | `EvalRunCreate` | 202 `EvalBatchOut` | 409 `eval_already_running`, 422 (unknown case id) | L3b |
| 20 | GET | `/api/evals/runs?limit=20` | - | 200 `EvalRunOut[]` (newest first) | - | L3b |
| 21 | GET | `/api/evals/runs/{eval_run_id}` | - | 200 `EvalRunDetail` | 404 | L3b |

Notes:
- #7: validation, dedup and status rules are in ARCHITECTURE §9. A document is answerable once its status is `ready`. Ingestion failures after 202 appear as `status="failed"` with `error` (for example `no_extractable_text`). The frontend polls #6 every 1.5 s while any document is `processing` (L1), and Realtime takes over in L3.
- #16 runs only allow-listed SQL, read-only. It powers record tables, and it is the debugging window into the same queries the agent uses. Queries with `agent: false` (KPI internals) are also callable here. `as_of` cannot be passed.
- #19 runs the batch in-process. Progress shows through #20 and #21 polling, or through Realtime on `eval_runs`/`eval_results`.

## 4. `POST /api/chat`: SSE stream

**Request example**
```json
{ "message": "Why does line 3 keep stopping and what should we do?",
  "history": [], "mode": "agent", "options": { "critic": true } }
```

**Event order (agent mode).** `[]` marks optional events, `( )*` repeats.
```
run_start
( node_start(plan) plan node_end
  [node_start(tools) (tool_call tool_result)* node_end]
  node_start(gate) node_end
  ( node_start(refuse) token* final done                       <- refusal path ends here
  | node_start(draft) token* node_end node_start(critic) critic node_end [draft_reset] ) )*   <- loop while action=replan
node_start(respond) final node_end done
```
`notice` may appear anywhere. `error` is always followed by `done{status:"error"}`.
- **direct** mode: `run_start token* final done`.
- **rag** mode: `run_start tool_call tool_result token* final done`.

**Example frames (abridged)**
```
event: run_start
id: 1
data: {"run_id":"6f0c...","seq":1,"ts":"2026-12-08T09:30:00Z","mode":"agent","provider":"anthropic","model":"claude-sonnet-5-5","model_cheap":"claude-haiku-5-5","demo_replay":false,"fault_injection":false}

event: plan
id: 3
data: {"run_id":"6f0c...","seq":3,"ts":"...","iteration":1,"plan":{"action":"execute","rationale":"Need line-3 incident history, stats by machine, and manual guidance.","steps":[
  {"id":"s1","tool":"search_docs","args":{"query":"capper torque drift stoppage causes","k":6},"depends_on":[]},
  {"id":"q1","tool":"query_records","args":{"query_name":"incidents_by_line","params":{"line":3,"days":30}},"depends_on":[]},
  {"id":"k1","tool":"compute_stats","args":{"dataset":"q1","op":"share","column":"downtime_min","group_by":"machine_id","top_n":3},"depends_on":["q1"]}]}}

event: tool_result
id: 8
data: {"run_id":"6f0c...","seq":8,"ts":"...","iteration":1,"step_id":"k1","tool":"compute_stats","ok":true,"duration_ms":4,"summary":"share of downtime_min by machine_id (top 3)","refs":["K1"],"preview":{"ref":"K1","op":"share","dataset":"q1","column":"downtime_min","group_by":"machine_id","value":null,"groups":[{"key":"CAP-301","value":41.7,"n":14}],"n":37,"unit":"%","description":"..."},"error":null}

event: token
id: 12
data: {"run_id":"6f0c...","seq":12,"ts":"...","text":"Line 3 stops are dominated by the capper CAP-301 ","draft_version":1}

event: critic
id: 40
data: {"run_id":"6f0c...","seq":40,"ts":"...","report":{"iteration":1,"verdict":"fail","numbers_checked":5,"numbers_verified":4,"mismatches":[{"value":"62.6%","context":"...accounts for 62.6% of downtime...","closest_value":41.7,"closest_ref":"K1"}],"invalid_refs":[],"missing_citations":false,"action":"replan","enforced":true}}

event: draft_reset
id: 41
data: {"run_id":"6f0c...","seq":41,"ts":"...","draft_version":2,"reason":"critic: 1 unsupported number"}

event: final
id: 77
data: {"run_id":"6f0c...","seq":77,"ts":"...","answer":"**Likely cause.** Line 3 stoppages are dominated by capper torque drift on CAP-301 (41.7% of downtime [K1]) ... [S2] ... [R:INC-1042]","refused":false,"refusal_reason":null,"citations":[{"ref":"S2","chunk_id":"...","doc_id":"...","doc_title":"CT-200 Capper Manual","doc_slug":"ct-200-capper-manual","page":null,"heading_path":["4 Troubleshooting","4.2 Torque drift"],"excerpt":"...","similarity":0.82}],"data_refs":[...],"stats":[...],"confidence":{"score":0.78,"band":"high","components":{"retrieval":0.9,"data":1.0,"critic":1.0},"revisions":1,"unverified_cap":false,"explanation":"5/5 numbers verified · sources 0.81 avg similarity · 1 revision"},"critic":{...},"iterations":2,"latency_ms":9120,"first_token_ms":2410,"demo_replay":false,"usage":{"input_tokens":9800,"output_tokens":820,"llm_calls":4,"cached_calls":0}}

event: done
id: 78
data: {"run_id":"6f0c...","seq":78,"ts":"...","status":"ok"}
```

**Frontend rules**
- On `token`, append to the current draft buffer, flushing via `requestAnimationFrame`.
- On `draft_reset`, archive the old draft into the timeline ("draft v1 rejected") and start an empty buffer.
- On `final`, replace the buffer with `final.answer` (authoritative) and render the chips.
- On `error`, show an inline error with retry when `retryable`.
- Abort with `AbortController` when the panel unmounts or the user presses Stop. The server then cancels the run.

**Stream errors** (`ErrorEvent.code`):
- `llm_rate_limited` (retryable; replay fallback is tried first if a recording exists);
- `llm_error`;
- `llm_timeout`;
- `tool_error` (only if **every** tool step failed; single failures are `tool_result.ok=false`);
- `run_timeout` (90 s);
- `forbidden_option` (`fault_injection` without `ALLOW_FAULT_INJECTION`);
- `internal_error`.

## 5. Health and domain

`GET /health` example:
```json
{"status":"ok","version":"0.3.0+8910a2f","db":{"ok":true,"latency_ms":41,"error":null},
 "llm":{"provider":"gemini","model":"gemini-3.8-flash","model_cheap":"gemini-3.5-flash-lite"},
 "embedding":{"model":"gemini-embedding-001","dim":1536},"domain":"manufacturing","demo_mode":false,"recordings":3,"max_mode":"agent"}
```
`GET /api/domain` returns the `DomainPublic` projection of `domain.yaml`. It never includes SQL, prompts or `forbidden_in_core`.

## 6. Documents

- `POST /api/documents`: `multipart/form-data`, repeated field `files`. Optional field `title` applies only when uploading a single file (default: filename without extension).
  - Response 202: `{"accepted":[DocumentOut{status:"processing"}],"rejected":[{"filename":"x.docx","code":"unsupported_type","message":"Only .pdf, .md, .txt"}]}`.
  - Duplicate detection uses the sha256 of the bytes. `details.existing_id` holds the existing document.
- `DELETE /api/documents/{doc_id}` removes the document and its chunks (FK cascade). Past `agent_runs` keep their citation snapshots, because citations are copied into the trace.

## 7. Dashboard and records

- `GET /api/kpis` reads the latest `kpi_snapshots` per key. If there are none yet, it computes live with `as_of=now()`. It adds `delta_24h` and a 48-point sparkline.
- `GET /api/charts/{chart_key}` runs the chart's allow-listed query with its params, merged with validated query-string overrides (same `ParamSpec` rules).
- `GET /api/refs/{ref_id}`: `ref_id` is a bare record id (`INC-1042`). The `R:` prefix is stripped if present. The id is matched against `entities[].id_pattern` in order, and the matching entity's `detail_query` runs with `%(id)s`. Response example: `{"ref":"R:INC-1042","entity":"incident","label":"INC-1042 · TRQ-02","fields":{...}}`.

## 8. Evals

`POST /api/evals/runs` request example: `{"variants":["critic_on","critic_off"],"concurrency":2}`. The response is 202 `EvalBatchOut`, with one `EvalRunOut` per variant (`status:"queued"`). Variants run sequentially, and cases run concurrently within a variant. The `metrics` definitions are in ARCHITECTURE §11, and the golden format is in DATA.md §6.

## 9. Tool schemas (agent-internal, also emitted in `tool_call` and `tool_result`)

| Tool | Args model | Result model | Executor | Side effects |
|---|---|---|---|---|
| `search_docs` | `SearchDocsArgs` | `SearchDocsResult` | Embed the query (`RETRIEVAL_QUERY`), `ORDER BY embedding <=> $q LIMIT k`, then drop chunks with similarity < `min_similarity` (counted in `dropped_below_threshold`). Assign `S<n>` refs, numbered globally across the run. | none |
| `query_records` | `QueryRecordsArgs`. The JSON schema sent to the planner has `query_name` as an **enum of agent-exposed query names**, and `params` documented per query from `ParamSpec`. | `QueryRecordsResult` | Allow-list lookup, then Pydantic validation of params against `ParamSpec` (type, min/max, enum, required, defaults), then inject `as_of`, then `BEGIN READ ONLY; SET LOCAL statement_timeout='3s'`, then bound execution, capped at 200 rows. Rows with `id_column` produce `R:<id>` refs. | none (read-only txn) |
| `compute_stats` | `ComputeStatsArgs` | `ComputeStatsResult` | Pure Python (`statistics`, sorting) over a dataset already in state. It validates that the column exists and is numeric (or a timestamp, for `time_column`). Assigns `K<n>`. `share` returns percent (0-100). `trend` returns the slope per day. `delta_pct` returns % change, last window vs previous. | none |

The tool registry is `backend/app/tools/__init__.py: TOOLS: dict[ToolName, Tool]`. Each `Tool` has `name`, `description` (generic text, plus the domain query catalogue for `query_records`), `args_model`, `result_model` and `async run(args, ctx) -> result`. `ctx` carries the pool, the embedder, the domain pack, the evidence and the stream writer.

## 10. Internal interfaces (graph to LLM, embedder, writer)

```python
# backend/app/ai/base.py
Tier = Literal["main", "cheap"]
class Message(BaseModel): role: Literal["system", "user", "assistant"]; content: str
class TextDelta(BaseModel): text: str
class LLMClient(Protocol):
    provider: LlmProvider
    async def stream_text(self, messages: list[Message], *, tier: Tier, purpose: str,
                          temperature: float = 0.2, max_tokens: int = 1200,
                          emit: bool = False) -> AsyncIterator[TextDelta]: ...
        # emit=True -> also writes {"type":"token", ...} via get_stream_writer(); only the draft node sets it
    async def complete_json(self, messages: list[Message], schema: type[T], *, tier: Tier = "cheap",
                            purpose: str, temperature: float = 0.0) -> T: ...  # validated; 1 repair retry
    def last_usage(self) -> Usage: ...
class Embedder(Protocol):
    model: str; dim: int
    async def embed(self, texts: list[str], *, task: Literal["document", "query"]) -> list[list[float]]: ...  # L2-normalised
class LLMError(Exception): code: Literal["rate_limited", "timeout", "provider_error", "invalid_output"]; retryable: bool
```
The **stream writer** payload is `{"type": <SseEventName>, **fields}` with no `run_id`, `seq` or `ts`. The API layer adds those.

## 11. Pydantic model names (backend) ↔ TS

Identical names: `ApiError`, `HealthResponse`, `DomainPublic`, `Branding`, `KpiSpec`, `ChartSpec`, `EntitySpec`, `RealtimeSpec`, `ChatRequest`, `ChatTurn`, `ChatOptions`, `Citation`, `DataRef`, `StatRef`, `StatGroup`, `Confidence`, `ConfidenceComponents`, `NumberMismatch`, `CriticReport`, the SSE payloads `RunStartEvent` ... `DoneEvent`, `Plan`, `PlanStep`, `SearchDocsArgs`, `RetrievedChunk`, `SearchDocsResult`, `QueryRecordsArgs`, `QueryRecordsResult`, `ComputeStatsArgs`, `ComputeStatsResult`, `RunSummary`, `RunDetail`, `DocumentOut`, `DocumentList`, `UploadRejection`, `UploadResponse`, `ChunkOut`, `ChunkList`, `SparkPoint`, `KpiValue`, `KpiList`, `ChartData`, `ChartList`, `ParamSpec`, `RecordQueryInfo`, `RecordQueryRequest`, `RecordDetail`, `GoldenCase`, `GoldenSet`, `EvalRunCreate`, `EvalMetrics`, `EvalRunOut`, `EvalBatchOut`, `EvalCaseScores`, `EvalCaseResult`, `EvalRunDetail`.

`SseBase` maps to the Pydantic base `SseEnvelope`. `PlanStep.args` is a discriminated union keyed on `tool` (`Annotated[..., Field(discriminator="tool")]` on a wrapper). TS keeps it as a plain union.

## 12. Realtime channels (browser ← Supabase, not FastAPI)

The client is `supabase.channel("db").on("postgres_changes", {event, schema:"public", table}, cb)` with the anon key. It is read-only, enforced by RLS plus GRANT (DATA.md §3).

| Table | Events | Consumer action | Layer |
|---|---|---|---|
| `kpi_snapshots` | INSERT | Update the matching KPI card value and sparkline in the TanStack cache; invalidate `charts` (throttled 2 s) | L3a |
| `incidents` (domain `feed`) | INSERT, UPDATE | Toast plus live feed row (`title_template`); invalidate `kpis`, `charts` | L3a |
| `machines` (domain) | UPDATE | Invalidate `charts` (status badges) | L3a |
| `documents` | INSERT, UPDATE, DELETE | Invalidate `documents` (replaces 1.5 s polling) | L3a |
| `eval_runs`, `eval_results` | INSERT, UPDATE | Invalidate `evals` (live progress) | L3b |

The domain table names come from `DomainPublic.realtime`. Frontend code never hard-codes them.
