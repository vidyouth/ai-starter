import type { SseEvent } from '@/api/sse'
import type {
  CriticReport,
  FinalEvent,
  PlanStep,
  SseEventMap,
  SseEventName,
} from '@/api/types'

// Fixture streams shaped like docs/API.md section 4. Timestamps are relative to BASE_MS.
export const RUN_ID = '6f0c0000-0000-4000-8000-000000000001'
export const BASE_MS = Date.parse('2026-12-08T09:30:00.000Z')

type Payload<K extends SseEventName> = Omit<SseEventMap[K], 'run_id' | 'seq' | 'ts'>

class StreamBuilder {
  readonly events: SseEvent[] = []
  private seq = 0

  add<K extends SseEventName>(event: K, atMs: number, data: Payload<K>): this {
    this.seq += 1
    const full = { run_id: RUN_ID, seq: this.seq, ts: new Date(BASE_MS + atMs).toISOString(), ...data }
    this.events.push({ event, id: String(this.seq), data: full } as unknown as SseEvent) // generic K cannot be correlated with the union member
    return this
  }
}

const planSteps: PlanStep[] = [
  { id: 's1', tool: 'search_docs', args: { query: 'capper torque drift stoppage causes', k: 6 }, depends_on: [] },
  { id: 'q1', tool: 'query_records', args: { query_name: 'incidents_by_line', params: { line: 3, days: 30 } }, depends_on: [] },
  {
    id: 'k1', tool: 'compute_stats',
    args: { dataset: 'q1', op: 'share', column: 'downtime_min', group_by: 'machine_id', top_n: 3 },
    depends_on: ['q1'],
  },
]

function passReport(iteration: number): CriticReport {
  return {
    iteration, verdict: 'pass', numbers_checked: 5, numbers_verified: 5, mismatches: [],
    invalid_refs: [], missing_citations: false, action: 'accept', enforced: true,
  }
}

function failReport(iteration: number): CriticReport {
  return {
    iteration, verdict: 'fail', numbers_checked: 5, numbers_verified: 4,
    mismatches: [{ value: '62.6%', context: '...accounts for 62.6% of downtime...', closest_value: 41.7, closest_ref: 'K1' }],
    invalid_refs: [], missing_citations: false, action: 'replan', enforced: true,
  }
}

function finalPayload(over: Partial<FinalEvent> = {}): Payload<'final'> {
  return {
    answer: 'Line 3 stops are dominated by capper torque drift on CAP-301 (41.7% of downtime [K1]).',
    refused: false, refusal_reason: null, citations: [], data_refs: [], stats: [],
    confidence: {
      score: 0.78, band: 'high', components: { retrieval: 0.9, data: 1, critic: 1 },
      revisions: 0, unverified_cap: false, explanation: '5/5 numbers verified',
    },
    critic: passReport(1), iterations: 1, latency_ms: 9120, first_token_ms: 2410,
    demo_replay: false, usage: { input_tokens: 9800, output_tokens: 820, llm_calls: 4, cached_calls: 0 },
    ...over,
  }
}

function runStart(b: StreamBuilder, demoReplay = false): void {
  b.add('run_start', 0, {
    mode: 'agent', provider: 'anthropic', model: 'claude-sonnet-5-5', model_cheap: 'claude-haiku-5-5',
    demo_replay: demoReplay, fault_injection: false,
  })
}

/** Iteration with s1 and q1 starting together (parallel), then k1 after q1. */
function planAndTools(b: StreamBuilder, it: number, t0: number): number {
  b.add('node_start', t0, { node: 'plan', iteration: it })
  b.add('plan', t0 + 900, { iteration: it, plan: { action: 'execute', rationale: 'Need incidents, stats and manuals.', steps: planSteps } })
  b.add('node_end', t0 + 910, { node: 'plan', iteration: it, duration_ms: 910 })
  const t = t0 + 920
  b.add('node_start', t, { node: 'tools', iteration: it })
  b.add('tool_call', t, { iteration: it, step_id: 's1', tool: 'search_docs', args: planSteps[0].args })
  b.add('tool_call', t, { iteration: it, step_id: 'q1', tool: 'query_records', args: planSteps[1].args })
  b.add('tool_result', t + 40, {
    iteration: it, step_id: 'q1', tool: 'query_records', ok: true, duration_ms: 40,
    summary: '37 rows', refs: ['R:INC-1042'], preview: null, error: null,
  })
  b.add('tool_call', t + 40, { iteration: it, step_id: 'k1', tool: 'compute_stats', args: planSteps[2].args })
  b.add('tool_result', t + 44, {
    iteration: it, step_id: 'k1', tool: 'compute_stats', ok: true, duration_ms: 4,
    summary: 'share of downtime_min by machine_id (top 3)', refs: ['K1'], preview: null, error: null,
  })
  b.add('tool_result', t + 380, {
    iteration: it, step_id: 's1', tool: 'search_docs', ok: true, duration_ms: 380,
    summary: '6 chunks, best match 0.83', refs: ['S1', 'S2', 'S3', 'S4', 'S5', 'S6'], preview: null, error: null,
  })
  b.add('node_end', t + 381, { node: 'tools', iteration: it, duration_ms: 381 })
  return t + 381
}

/** Happy path: one iteration, critic passes, respond. */
export function successStream(): SseEvent[] {
  const b = new StreamBuilder()
  runStart(b)
  const t = planAndTools(b, 1, 10)
  b.add('node_start', t + 5, { node: 'gate', iteration: 1 })
  b.add('node_end', t + 6, { node: 'gate', iteration: 1, duration_ms: 1 })
  b.add('node_start', t + 10, { node: 'draft', iteration: 1 })
  b.add('token', t + 1500, { text: 'Line 3 stops are dominated by ', draft_version: 1 })
  b.add('token', t + 1520, { text: 'capper torque drift.', draft_version: 1 })
  b.add('node_end', t + 4000, { node: 'draft', iteration: 1, duration_ms: 3990 })
  b.add('node_start', t + 4010, { node: 'critic', iteration: 1 })
  b.add('critic', t + 4300, { report: passReport(1) })
  b.add('node_end', t + 4310, { node: 'critic', iteration: 1, duration_ms: 300 })
  b.add('node_start', t + 4320, { node: 'respond', iteration: 1 })
  b.add('final', t + 4400, finalPayload())
  b.add('node_end', t + 4401, { node: 'respond', iteration: 1, duration_ms: 81 })
  b.add('done', t + 4402, { status: 'ok' })
  return b.events
}

/** Critic rejects draft v1 (62.6% not in evidence), loops back, second iteration passes. */
export function criticFailThenPassStream(): SseEvent[] {
  const b = new StreamBuilder()
  runStart(b)
  let t = planAndTools(b, 1, 10)
  b.add('node_start', t + 5, { node: 'gate', iteration: 1 })
  b.add('node_end', t + 6, { node: 'gate', iteration: 1, duration_ms: 1 })
  b.add('node_start', t + 10, { node: 'draft', iteration: 1 })
  b.add('token', t + 1500, { text: 'CAP-301 accounts for 62.6% of downtime.', draft_version: 1 })
  b.add('node_end', t + 3000, { node: 'draft', iteration: 1, duration_ms: 2990 })
  b.add('node_start', t + 3010, { node: 'critic', iteration: 1 })
  b.add('critic', t + 3300, { report: failReport(1) })
  b.add('node_end', t + 3310, { node: 'critic', iteration: 1, duration_ms: 300 })
  b.add('draft_reset', t + 3320, { draft_version: 2, reason: 'critic: 1 unsupported number' })
  t = planAndTools(b, 2, t + 3400)
  b.add('node_start', t + 5, { node: 'gate', iteration: 2 })
  b.add('node_end', t + 6, { node: 'gate', iteration: 2, duration_ms: 1 })
  b.add('node_start', t + 10, { node: 'draft', iteration: 2 })
  b.add('token', t + 1500, { text: 'CAP-301 accounts for 41.7% of downtime.', draft_version: 2 })
  b.add('node_end', t + 3000, { node: 'draft', iteration: 2, duration_ms: 2990 })
  b.add('node_start', t + 3010, { node: 'critic', iteration: 2 })
  b.add('critic', t + 3300, { report: passReport(2) })
  b.add('node_end', t + 3310, { node: 'critic', iteration: 2, duration_ms: 300 })
  b.add('node_start', t + 3320, { node: 'respond', iteration: 2 })
  b.add('final', t + 3400, finalPayload({ iterations: 2, latency_ms: 9120, critic: passReport(2) }))
  b.add('node_end', t + 3401, { node: 'respond', iteration: 2, duration_ms: 81 })
  b.add('done', t + 3402, { status: 'ok' })
  return b.events
}

/** Weak evidence: the gate routes to refuse, which has no node_end and ends the run. */
export function refusalStream(): SseEvent[] {
  const b = new StreamBuilder()
  runStart(b)
  const t = planAndTools(b, 1, 10)
  b.add('node_start', t + 5, { node: 'gate', iteration: 1 })
  b.add('node_end', t + 6, { node: 'gate', iteration: 1, duration_ms: 1 })
  b.add('node_start', t + 10, { node: 'refuse', iteration: 1 })
  b.add('token', t + 300, { text: 'I could not find enough evidence.', draft_version: 1 })
  b.add('final', t + 320, finalPayload({
    answer: 'I could not find enough evidence to answer this.', refused: true,
    refusal_reason: 'weak_evidence', confidence: null, critic: null, latency_ms: t + 320,
  }))
  b.add('done', t + 321, { status: 'ok' })
  return b.events
}

/** A rate-limit error mid-search; error is always followed by done{status:"error"}. */
export function errorStream(): SseEvent[] {
  const b = new StreamBuilder()
  runStart(b)
  b.add('node_start', 10, { node: 'plan', iteration: 1 })
  b.add('plan', 900, { iteration: 1, plan: { action: 'execute', rationale: 'Search manuals.', steps: [planSteps[0]] } })
  b.add('node_end', 910, { node: 'plan', iteration: 1, duration_ms: 900 })
  b.add('node_start', 920, { node: 'tools', iteration: 1 })
  b.add('tool_call', 920, { iteration: 1, step_id: 's1', tool: 'search_docs', args: planSteps[0].args })
  b.add('error', 1500, { code: 'llm_rate_limited', message: 'Provider rate limit reached.', retryable: true, node: 'tools' })
  b.add('done', 1501, { status: 'error' })
  return b.events
}

/** Recorded run served in demo mode: same shape as success, flagged demo_replay, plus a notice. */
export function replayStream(): SseEvent[] {
  const b = new StreamBuilder()
  runStart(b, true)
  b.add('notice', 5, { level: 'info', code: 'replay_fallback', message: 'Live LLM unavailable, replaying recorded run' })
  const t = planAndTools(b, 1, 10)
  b.add('node_start', t + 5, { node: 'gate', iteration: 1 })
  b.add('node_end', t + 6, { node: 'gate', iteration: 1, duration_ms: 1 })
  b.add('node_start', t + 10, { node: 'draft', iteration: 1 })
  b.add('token', t + 100, { text: 'Replayed answer.', draft_version: 1 })
  b.add('node_end', t + 200, { node: 'draft', iteration: 1, duration_ms: 190 })
  b.add('node_start', t + 210, { node: 'critic', iteration: 1 })
  b.add('critic', t + 250, { report: passReport(1) })
  b.add('node_end', t + 260, { node: 'critic', iteration: 1, duration_ms: 50 })
  b.add('node_start', t + 270, { node: 'respond', iteration: 1 })
  b.add('final', t + 300, finalPayload({ demo_replay: true, latency_ms: t + 300 }))
  b.add('node_end', t + 301, { node: 'respond', iteration: 1, duration_ms: 31 })
  b.add('done', t + 302, { status: 'ok' })
  return b.events
}
