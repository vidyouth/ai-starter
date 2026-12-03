// Mirrors docs/API.md section 2 verbatim. Contract changes land in API.md first.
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
// eslint-disable-next-line @typescript-eslint/no-empty-object-type -- verbatim from API.md
export interface ComputeStatsResult extends StatRef {}

export interface PlanStep { id: string; tool: ToolName; args: SearchDocsArgs | QueryRecordsArgs | ComputeStatsArgs; depends_on: string[] }
export interface Plan { action: "execute" | "redraft"; steps: PlanStep[]; rationale: string }  // steps <= 6, id ^[a-z][a-z0-9_]{0,15}$

// ---------- runs ----------
export interface RunSummary {
  id: UUID; created_at: ISODateTime; question: string; mode: ChatMode; status: "ok" | "error" | "cancelled" | "running";   // "running" is returned by the backend but missing from API.md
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
