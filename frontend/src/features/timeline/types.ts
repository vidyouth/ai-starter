import type {
  ChatMode,
  Confidence,
  CriticReport,
  ErrorEvent,
  FinalEvent,
  JsonScalar,
  LlmProvider,
  NodeName,
  NoticeEvent,
  NumberMismatch,
  ToolResultEvent,
  ToolName,
} from '@/api/types'

export type StepState = 'pending' | 'active' | 'done' | 'failed'
export type StepKind = 'plan' | 'tool' | 'draft' | 'critic' | 'respond' | 'refuse'
export type RunStatus = 'idle' | 'running' | 'done' | 'refused' | 'error' | 'cancelled'

/** One SFC step. Times are ms since run_start (the shared trace axis). */
export interface TimelineStep {
  key: string
  kind: StepKind
  /** Node name for node steps, tool name for tool steps. */
  name: NodeName | ToolName
  /** Plan step id (tool steps only), e.g. "q1". */
  stepId: string | null
  state: StepState
  startMs: number | null
  endMs: number | null
  /** Plan dependencies (tool steps only). */
  dependsOn: string[]
  /** Dependency depth: steps with the same wave run concurrently. */
  wave: number
  /** Rail index inside the wave: 0 = main rail, 1+ = parallel branches. */
  rail: number
  args: Record<string, unknown> | null
  summary: string | null
  /** Result preview from tool_result (rows truncated to 10); shown in the run detail inspector. */
  preview: ToolResultEvent['preview']
  refs: string[]
  error: string | null
  mismatches: NumberMismatch[]
}

export interface TimelineTransition {
  kind: 'gate' | 'critic'
  passed: boolean
  label: string
  atMs: number
}

export interface TimelineJump {
  to: 'plan'
  fromIteration: number
  toIteration: number
  reason: string
}

export interface TimelineIteration {
  n: number
  rationale: string | null
  planAction: 'execute' | 'redraft' | null
  steps: TimelineStep[]
  transitions: TimelineTransition[]
  /** Set when the critic (or a draft reset) sent the run back to Plan. */
  jump: TimelineJump | null
  critic: CriticReport | null
}

export interface DraftBuffer { version: number; text: string }
export interface ArchivedDraft { version: number; text: string; reason: string; iteration: number }

export interface TimelineState {
  runId: string | null
  status: RunStatus
  mode: ChatMode | null
  provider: LlmProvider | null
  model: string | null
  demoReplay: boolean
  /** Epoch ms of run_start; all step times are relative to it. */
  startedAtMs: number | null
  /** Run length in ms (final.latency_ms when present, else last event offset). */
  durationMs: number | null
  lastSeq: number
  iterations: TimelineIteration[]
  draft: DraftBuffer
  archivedDrafts: ArchivedDraft[]
  notices: NoticeEvent[]
  final: FinalEvent | null
  confidence: Confidence | null
  error: Pick<ErrorEvent, 'code' | 'message' | 'retryable' | 'node'> | null
}

export type { JsonScalar }
