import type { SseEvent } from '@/api/sse'
import type { CriticReport, NodeName, PlanStep, SseEventName } from '@/api/types'
import type { StepKind, TimelineIteration, TimelineState, TimelineStep } from './types'

export const initialTimelineState: TimelineState = {
  runId: null,
  status: 'idle',
  mode: null,
  provider: null,
  model: null,
  demoReplay: false,
  startedAtMs: null,
  durationMs: null,
  lastSeq: 0,
  iterations: [],
  draft: { version: 1, text: '' },
  archivedDrafts: [],
  notices: [],
  final: null,
  confidence: null,
  error: null,
}

const KNOWN: ReadonlySet<string> = new Set<SseEventName>([
  'run_start', 'node_start', 'node_end', 'plan', 'tool_call', 'tool_result', 'token',
  'draft_reset', 'critic', 'notice', 'final', 'error', 'done',
])

/** Nodes drawn as steps. `tools` is a container and `gate` becomes a transition. */
const NODE_KIND: Partial<Record<NodeName, StepKind>> = {
  plan: 'plan', draft: 'draft', critic: 'critic', respond: 'respond', refuse: 'refuse',
}

function offset(state: TimelineState, ts: string): number {
  const t = Date.parse(ts)
  if (state.startedAtMs === null || Number.isNaN(t)) return 0
  return Math.max(0, t - state.startedAtMs)
}

function blankStep(
  partial: Pick<TimelineStep, 'key' | 'kind' | 'name'> & Partial<TimelineStep>,
): TimelineStep {
  return {
    stepId: null, state: 'pending', startMs: null, endMs: null, dependsOn: [], wave: 0, rail: 0,
    args: null, summary: null, preview: null, refs: [], error: null, mismatches: [], ...partial,
  }
}

function ensureIteration(its: TimelineIteration[], n: number): TimelineIteration[] {
  if (its.some((i) => i.n === n)) return its
  return [...its, {
    n, rationale: null, planAction: null, steps: [], transitions: [], jump: null, critic: null,
  }]
}

function patchIteration(
  state: TimelineState,
  n: number,
  fn: (it: TimelineIteration) => TimelineIteration,
): TimelineState {
  return { ...state, iterations: ensureIteration(state.iterations, n).map((it) => (it.n === n ? fn(it) : it)) }
}

function upsertStep(it: TimelineIteration, step: TimelineStep): TimelineIteration {
  const exists = it.steps.some((s) => s.key === step.key)
  return {
    ...it,
    steps: exists ? it.steps.map((s) => (s.key === step.key ? { ...s, ...step } : s)) : [...it.steps, step],
  }
}

function patchStep(it: TimelineIteration, key: string, patch: Partial<TimelineStep>): TimelineIteration {
  return { ...it, steps: it.steps.map((s) => (s.key === key ? { ...s, ...patch } : s)) }
}

/** Wave = 1 + max(wave of dependencies); rail = position inside the wave (parallel branches). */
export function layoutPlanSteps(steps: PlanStep[]): Map<string, { wave: number; rail: number }> {
  const waves = new Map<string, number>()
  const waveOf = (id: string, seen: Set<string>): number => {
    const known = waves.get(id)
    if (known !== undefined) return known
    const step = steps.find((s) => s.id === id)
    if (!step || seen.has(id)) return 0
    seen.add(id)
    const w = step.depends_on.length === 0 ? 0 : 1 + Math.max(...step.depends_on.map((d) => waveOf(d, seen)))
    waves.set(id, w)
    return w
  }
  for (const s of steps) waveOf(s.id, new Set())
  const perWave = new Map<number, number>()
  const out = new Map<string, { wave: number; rail: number }>()
  for (const s of steps) {
    const wave = waves.get(s.id) ?? 0
    const rail = perWave.get(wave) ?? 0
    perWave.set(wave, rail + 1)
    out.set(s.id, { wave, rail })
  }
  return out
}

/** Close anything still running (refuse has no node_end; errors and done end the run). */
function closeActive(state: TimelineState, atMs: number, as: 'done' | 'failed'): TimelineState {
  return {
    ...state,
    iterations: state.iterations.map((it) => ({
      ...it,
      steps: it.steps.map((s) => (s.state === 'active' ? { ...s, state: as, endMs: atMs } : s)),
    })),
  }
}

function criticLabel(r: CriticReport): string {
  if (r.verdict === 'pass') return `${r.numbers_verified} of ${r.numbers_checked} numbers verified`
  const bad = r.mismatches.length + r.invalid_refs.length
  if (bad > 0) return `${bad} unsupported ${bad === 1 ? 'claim' : 'claims'}`
  return r.missing_citations ? 'Missing citations' : 'Check failed'
}

function lastIterationN(state: TimelineState): number {
  return state.iterations.length ? state.iterations[state.iterations.length - 1].n : 1
}

/**
 * Pure reducer from SSE events to the timeline model. Unknown events, events from
 * another run, and duplicate or replayed frames (seq not increasing) are ignored.
 */
export function timelineReducer(state: TimelineState, ev: SseEvent): TimelineState {
  if (!KNOWN.has(ev.event)) return state

  if (ev.event === 'run_start') {
    const d = ev.data
    return {
      ...initialTimelineState,
      runId: d.run_id, status: 'running', mode: d.mode, provider: d.provider, model: d.model,
      demoReplay: d.demo_replay, startedAtMs: Date.parse(d.ts), lastSeq: d.seq,
    }
  }

  if (state.status === 'idle' || ev.data.run_id !== state.runId) return state
  if (ev.data.seq <= state.lastSeq) return state
  const s0: TimelineState = { ...state, lastSeq: ev.data.seq }
  const at = offset(s0, ev.data.ts)

  switch (ev.event) {
    case 'node_start': {
      const { node, iteration } = ev.data
      let s = s0
      if (node === 'draft' || node === 'refuse') {
        // The gate has no step of its own: it is the transition into draft or refuse.
        s = patchIteration(s, iteration, (it) =>
          it.transitions.some((t) => t.kind === 'gate')
            ? it
            : {
                ...it,
                transitions: [...it.transitions, {
                  kind: 'gate', passed: node === 'draft', atMs: at,
                  label: node === 'draft' ? 'Evidence sufficient' : 'Evidence too weak',
                }],
              })
      }
      const kind = NODE_KIND[node]
      if (!kind) return { ...s, iterations: ensureIteration(s.iterations, iteration) }
      return patchIteration(s, iteration, (it) =>
        upsertStep(it, blankStep({ key: `n:${iteration}:${node}`, kind, name: node, state: 'active', startMs: at })))
    }
    case 'node_end': {
      const { node, iteration } = ev.data
      if (!NODE_KIND[node]) return s0
      const key = `n:${iteration}:${node}`
      return patchIteration(s0, iteration, (it) => {
        const cur = it.steps.find((x) => x.key === key)
        if (!cur || cur.state === 'failed') return it
        return patchStep(it, key, { state: 'done', endMs: at })
      })
    }
    case 'plan': {
      const { iteration, plan } = ev.data
      const layout = layoutPlanSteps(plan.steps)
      return patchIteration(s0, iteration, (it) => {
        let next: TimelineIteration = { ...it, rationale: plan.rationale, planAction: plan.action }
        for (const p of plan.steps) {
          const pos = layout.get(p.id) ?? { wave: 0, rail: 0 }
          next = upsertStep(next, blankStep({
            key: `t:${iteration}:${p.id}`, kind: 'tool', name: p.tool, stepId: p.id,
            dependsOn: p.depends_on, wave: pos.wave, rail: pos.rail, args: { ...p.args },
          }))
        }
        return next
      })
    }
    case 'tool_call': {
      const d = ev.data
      const key = `t:${d.iteration}:${d.step_id}`
      return patchIteration(s0, d.iteration, (it) =>
        it.steps.some((x) => x.key === key)
          ? patchStep(it, key, { state: 'active', startMs: at, args: { ...d.args } })
          : upsertStep(it, blankStep({
              key, kind: 'tool', name: d.tool, stepId: d.step_id, state: 'active', startMs: at, args: { ...d.args },
            })))
    }
    case 'tool_result': {
      const d = ev.data
      const key = `t:${d.iteration}:${d.step_id}`
      return patchIteration(s0, d.iteration, (it) => {
        const cur = it.steps.find((x) => x.key === key)
        const startMs = cur?.startMs ?? Math.max(0, at - d.duration_ms)
        const base: Partial<TimelineStep> = {
          state: d.ok ? 'done' : 'failed', startMs, endMs: startMs + d.duration_ms,
          summary: d.summary, preview: d.preview, refs: d.refs, error: d.error,
        }
        return cur
          ? patchStep(it, key, base)
          : upsertStep(it, blankStep({ key, kind: 'tool', name: d.tool, stepId: d.step_id, ...base }))
      })
    }
    case 'token': {
      const d = ev.data
      const draft = d.draft_version === s0.draft.version
        ? { ...s0.draft, text: s0.draft.text + d.text }
        : { version: d.draft_version, text: d.text }
      return { ...s0, draft }
    }
    case 'draft_reset': {
      const d = ev.data
      const n = lastIterationN(s0)
      const archived = { version: s0.draft.version, text: s0.draft.text, reason: d.reason, iteration: n }
      const s = patchIteration(s0, n, (i) => (i.jump ? { ...i, jump: { ...i.jump, reason: d.reason } } : i))
      return { ...s, archivedDrafts: [...s.archivedDrafts, archived], draft: { version: d.draft_version, text: '' } }
    }
    case 'critic': {
      const r = ev.data.report
      const key = `n:${r.iteration}:critic`
      const failed = r.verdict === 'fail'
      return patchIteration(s0, r.iteration, (it) => {
        let next: TimelineIteration = it.steps.some((x) => x.key === key)
          ? patchStep(it, key, { mismatches: r.mismatches, ...(failed ? { state: 'failed' as const } : {}) })
          : it
        next = {
          ...next,
          critic: r,
          transitions: [...next.transitions, { kind: 'critic', passed: !failed, label: criticLabel(r), atMs: at }],
        }
        if (r.action === 'replan') {
          next = {
            ...next,
            jump: { to: 'plan', fromIteration: r.iteration, toIteration: r.iteration + 1, reason: criticLabel(r) },
          }
        }
        return next
      })
    }
    case 'notice':
      return { ...s0, notices: [...s0.notices, ev.data] }
    case 'final': {
      const d = ev.data
      const s = closeActive(s0, at, 'done')
      return {
        ...s, final: d, confidence: d.confidence, durationMs: d.latency_ms,
        status: d.refused ? 'refused' : s.status,
        draft: { ...s.draft, text: d.answer },
      }
    }
    case 'error': {
      const d = ev.data
      const s = closeActive(s0, at, 'failed')
      return {
        ...s, status: 'error', durationMs: s.durationMs ?? at,
        error: { code: d.code, message: d.message, retryable: d.retryable, node: d.node },
      }
    }
    case 'done': {
      const s = closeActive(s0, at, ev.data.status === 'ok' ? 'done' : 'failed')
      const status = ev.data.status === 'error' ? 'error'
        : ev.data.status === 'cancelled' ? 'cancelled'
        : s.status === 'refused' ? 'refused' : 'done'
      return { ...s, status, durationMs: s.durationMs ?? at }
    }
    default:
      return s0
  }
}

export function reduceEvents(
  events: readonly SseEvent[],
  from: TimelineState = initialTimelineState,
): TimelineState {
  return events.reduce(timelineReducer, from)
}

/** Client-side Stop: the connection is gone, so no `done` event will arrive. */
export function cancelTimeline(state: TimelineState): TimelineState {
  if (state.status !== 'running') return state
  const last = allSteps(state).reduce((m, st) => Math.max(m, st.endMs ?? st.startMs ?? 0), 0)
  const at = state.startedAtMs === null ? last : Math.max(last, Date.now() - state.startedAtMs)
  return { ...closeActive(state, at, 'failed'), status: 'cancelled', durationMs: state.durationMs ?? at }
}

export const isTerminal = (s: TimelineState): boolean =>
  s.status === 'done' || s.status === 'refused' || s.status === 'error' || s.status === 'cancelled'

/** All steps across iterations in order (trace column input). */
export function allSteps(state: TimelineState): TimelineStep[] {
  return state.iterations.flatMap((i) => i.steps)
}
