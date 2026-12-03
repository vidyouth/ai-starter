import type { NodeName, ToolName } from '@/api/types'
import type { TimelineIteration, TimelineState, TimelineStep } from './types'

/** Core map from node and tool ids to plain-language step names. Domain-neutral on purpose. */
const LABEL: Record<NodeName | ToolName, string> = {
  plan: 'Plan',
  tools: 'Run tools',
  gate: 'Check evidence',
  draft: 'Draft answer',
  critic: 'Check numbers',
  respond: 'Respond',
  refuse: 'Decline to answer',
  search_docs: 'Search documents',
  query_records: 'Query records',
  compute_stats: 'Compute stats',
}

export function stepLabel(step: TimelineStep): string {
  return LABEL[step.name]
}

export function formatMs(ms: number): string {
  if (ms < 1000) return `${Math.round(ms)} ms`
  return `${(ms / 1000).toFixed(2)} s`
}

export function formatAxis(ms: number): string {
  return `${(ms / 1000).toFixed(1)} s`
}

export function stepDuration(step: TimelineStep): number | null {
  return step.startMs !== null && step.endMs !== null ? step.endMs - step.startMs : null
}

/** "S1","S2","S3" -> "S1-S3"; record refs lose their "R:" prefix. */
export function compressRefs(refs: readonly string[]): string[] {
  const out: string[] = []
  let run: { prefix: string; from: number; to: number } | null = null
  const flush = () => {
    if (!run) return
    out.push(run.from === run.to ? `${run.prefix}${run.from}` : `${run.prefix}${run.from}-${run.prefix}${run.to}`)
    run = null
  }
  for (const ref of refs) {
    const m = /^([A-Z]+)(\d+)$/.exec(ref)
    if (!m) {
      flush()
      out.push(ref.replace(/^R:/, ''))
      continue
    }
    const n = Number(m[2])
    if (run && run.prefix === m[1] && n === run.to + 1) run.to = n
    else {
      flush()
      run = { prefix: m[1], from: n, to: n }
    }
  }
  flush()
  return out
}

export function asText(v: unknown): string | null {
  return typeof v === 'string' && v.length > 0 ? v : null
}

/** "line 3, days 30" from a params object; scalars only, so no domain knowledge needed. */
export function paramsText(v: unknown): string | null {
  if (typeof v !== 'object' || v === null || Array.isArray(v)) return null
  const parts = Object.entries(v).flatMap(([k, val]) =>
    typeof val === 'string' || typeof val === 'number' || typeof val === 'boolean' ? [`${k} ${String(val)}`] : [])
  return parts.length ? parts.join(', ') : null
}

/** One-line reason a draft was rejected, for the collapsed older run. */
export function rejectionSummary(it: TimelineIteration): string {
  const m = it.critic?.mismatches[0]
  if (m) return `draft rejected, ${m.value} not in evidence`
  if (it.critic && it.critic.invalid_refs.length) return 'draft rejected, unknown references'
  return 'draft rejected'
}

export function iterationCount(state: TimelineState): number {
  return state.iterations.length
}

export function runSummary(state: TimelineState, axisMs: number): string {
  const n = iterationCount(state)
  const its = `${n} ${n === 1 ? 'iteration' : 'iterations'}`
  switch (state.status) {
    case 'running': return 'Running'
    case 'refused': return `Declined after ${formatAxis(axisMs)}`
    case 'error': return `Failed after ${formatAxis(axisMs)}`
    case 'cancelled': return 'Stopped'
    default: return `${formatAxis(axisMs)}, ${its}`
  }
}

/** Collapsed older run: "Iteration 1: draft rejected, 62.6% not in evidence". */
export function collapsedSummary(state: TimelineState, axisMs: number): string {
  const rejected = state.iterations.filter((i) => i.jump !== null)
  if (rejected.length === 0) return runSummary(state, axisMs)
  return rejected.map((i) => `Iteration ${i.n}: ${rejectionSummary(i)}`).join('; ')
}

/** Text for the aria-live region. */
export function statusAnnouncement(state: TimelineState, axisMs: number): string {
  switch (state.status) {
    case 'idle': return ''
    case 'running': {
      const steps = state.iterations.flatMap((i) => i.steps)
      const active = [...steps].reverse().find((s) => s.state === 'active')
      return active ? `Running: ${stepLabel(active)}` : 'Agent run started'
    }
    case 'refused': return 'Run finished without an answer: not enough evidence'
    case 'error': return `Run failed: ${state.error?.message ?? 'unknown error'}`
    case 'cancelled': return 'Run stopped'
    default: return `Run finished in ${formatAxis(axisMs)}`
  }
}
