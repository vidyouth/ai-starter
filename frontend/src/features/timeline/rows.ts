import { isTerminal } from './reducer'
import type { TimelineIteration, TimelineState, TimelineStep } from './types'

export interface RailFlags {
  lit: boolean
  half: boolean
  jump: boolean
  start: boolean
  end: boolean
}

export type Row =
  | { kind: 'iteration'; key: string; n: number; rail: RailFlags }
  | { kind: 'par'; key: string; edge: 'open' | 'close'; on: boolean }
  | {
      kind: 'step'
      key: string
      step: TimelineStep
      iteration: TimelineIteration
      initial: boolean
      /** Inside a parallel block: two rails are drawn. */
      branched: boolean
      branch: 0 | 1
      rail: RailFlags
      /** Second rail lit state (branched rows only). */
      railB: boolean
    }
  | {
      kind: 'transition'
      key: string
      tone: 'ok' | 'bad' | 'neutral'
      label: string
      jump: boolean
      rail: RailFlags
    }

const flags = (over: Partial<RailFlags> = {}): RailFlags => ({
  lit: true, half: false, jump: false, start: false, end: false, ...over,
})

/** A step with dependencies sits on its first dependency's rail; roots use the reducer rail. */
function branchOf(step: TimelineStep, byId: Map<string, TimelineStep>, depth = 0): 0 | 1 {
  const dep = depth < 8 && step.dependsOn.length ? byId.get(step.dependsOn[0]) : undefined
  if (dep) return branchOf(dep, byId, depth + 1)
  return step.rail > 0 ? 1 : 0
}

const started = (s: TimelineStep): boolean => s.state !== 'pending'
const settled = (s: TimelineStep): boolean => s.state === 'done' || s.state === 'failed'

function iterationRows(it: TimelineIteration, prev: TimelineIteration | undefined): Row[] {
  const rows: Row[] = []
  const k = (s: string) => `${it.n}:${s}`

  if (prev) rows.push({ kind: 'iteration', key: k('iter'), n: it.n, rail: flags({ jump: prev.jump !== null }) })

  const stepRow = (step: TimelineStep, extra: Partial<Extract<Row, { kind: 'step' }>> = {}): Row => ({
    kind: 'step', key: step.key, step, iteration: it, initial: false, branched: false, branch: 0,
    rail: flags({ lit: started(step), half: step.state === 'active' }), railB: false, ...extra,
  })

  const plan = it.steps.find((s) => s.kind === 'plan')
  if (plan) rows.push(stepRow(plan, { initial: it.n === 1 }))

  const tools = it.steps.filter((s) => s.kind === 'tool')
  if (tools.length) {
    const byId = new Map(tools.flatMap((s) => (s.stepId ? [[s.stepId, s] as const] : [])))
    const ordered = tools
      .map((s, i) => ({ s, i, b: branchOf(s, byId) }))
      .sort((a, b) => a.s.wave - b.s.wave || a.b - b.b || a.i - b.i)
    const parallel = tools.some((s) => tools.some((o) => o !== s && o.wave === s.wave))
    const blockStarted = tools.some(started)
    if (parallel) rows.push({ kind: 'par', key: k('par-open'), edge: 'open', on: blockStarted })
    for (const { s, b } of ordered) {
      rows.push(parallel
        ? stepRow(s, {
            branched: true, branch: b,
            rail: flags({ lit: blockStarted }),
            railB: b === 1 ? started(s) : blockStarted,
          })
        : stepRow(s))
    }
    if (parallel) rows.push({ kind: 'par', key: k('par-close'), edge: 'close', on: tools.every(settled) })
  }

  const gate = it.transitions.find((t) => t.kind === 'gate')
  if (gate) {
    rows.push({ kind: 'transition', key: k('gate'), tone: 'neutral', label: gate.label, jump: false, rail: flags() })
  }

  for (const kind of ['draft', 'refuse', 'critic'] as const) {
    const step = it.steps.find((s) => s.kind === kind)
    if (step) rows.push(stepRow(step))
  }

  const verdict = it.transitions.find((t) => t.kind === 'critic')
  if (it.jump) {
    rows.push({
      kind: 'transition', key: k('jump'), tone: 'bad', jump: true, label: "Back to Plan with the critic's feedback",
      rail: flags({ jump: true }),
    })
  } else if (verdict) {
    rows.push({
      kind: 'transition', key: k('verdict'), tone: verdict.passed ? 'ok' : 'bad', jump: false,
      label: verdict.passed ? 'Pass' : verdict.label, rail: flags(),
    })
  }

  const respond = it.steps.find((s) => s.kind === 'respond')
  if (respond) rows.push(stepRow(respond))

  return rows
}

/** Flatten the timeline model into the ordered list of SFC rows. */
export function buildRows(state: TimelineState): Row[] {
  const rows = state.iterations.flatMap((it, i) => iterationRows(it, state.iterations[i - 1]))
  const first = rows[0]
  if (first?.kind === 'step') first.rail = { ...first.rail, start: true }
  const last = rows[rows.length - 1]
  if (last && last.kind !== 'par' && isTerminal(state)) last.rail = { ...last.rail, end: true }
  return rows
}
