import { describe, expect, it } from 'vitest'
import type { SseEvent } from '@/api/sse'
import {
  criticFailThenPassStream, errorStream, refusalStream, replayStream, successStream, RUN_ID,
} from './fixtures'
import {
  allSteps, initialTimelineState, isTerminal, layoutPlanSteps, reduceEvents, timelineReducer,
} from './reducer'

const tool = (state: ReturnType<typeof reduceEvents>, it: number, id: string) => {
  const step = state.iterations.find((i) => i.n === it)?.steps.find((s) => s.stepId === id)
  if (!step) throw new Error(`missing step ${id}`)
  return step
}

describe('timelineReducer', () => {
  it('starts a run and records meta', () => {
    const s = reduceEvents(successStream().slice(0, 1))
    expect(s).toMatchObject({ runId: RUN_ID, status: 'running', mode: 'agent', demoReplay: false })
  })

  it('parallel steps share a start time; a dependent step starts after its dependency', () => {
    const s = reduceEvents(successStream())
    const s1 = tool(s, 1, 's1')
    const q1 = tool(s, 1, 'q1')
    const k1 = tool(s, 1, 'k1')
    expect(s1.startMs).toBe(q1.startMs)
    expect(s1.wave).toBe(q1.wave)
    expect(s1.rail).not.toBe(q1.rail)
    expect(k1.wave).toBe(1)
    expect(k1.startMs).toBe((q1.startMs ?? 0) + 40)
    // s1 is still running while q1 and k1 finish: overlapping bars.
    expect(s1.endMs).toBeGreaterThan(k1.endMs ?? 0)
  })

  it('success: single iteration, all steps done, gate and critic transitions, no jump', () => {
    const s = reduceEvents(successStream())
    expect(s.status).toBe('done')
    expect(s.iterations).toHaveLength(1)
    const it = s.iterations[0]
    expect(it.jump).toBeNull()
    expect(it.transitions.map((t) => [t.kind, t.passed])).toEqual([['gate', true], ['critic', true]])
    expect(allSteps(s).every((x) => x.state === 'done')).toBe(true)
    expect(it.steps.map((x) => x.kind)).toEqual(['plan', 'tool', 'tool', 'tool', 'draft', 'critic', 'respond'])
    expect(s.final?.answer).toContain('41.7%')
    expect(s.confidence?.band).toBe('high')
  })

  it('tool results record summary, refs and measured duration', () => {
    const s = reduceEvents(successStream())
    const s1 = tool(s, 1, 's1')
    expect(s1.summary).toBe('6 chunks, best match 0.83')
    expect(s1.refs).toHaveLength(6)
    expect((s1.endMs ?? 0) - (s1.startMs ?? 0)).toBe(380)
  })

  it('critic fail produces a jump to iteration 2 and marks the critic step failed', () => {
    const s = reduceEvents(criticFailThenPassStream())
    expect(s.iterations.map((i) => i.n)).toEqual([1, 2])
    const first = s.iterations[0]
    expect(first.jump).toMatchObject({ to: 'plan', fromIteration: 1, toIteration: 2 })
    expect(first.steps.find((x) => x.kind === 'critic')).toMatchObject({ state: 'failed' })
    expect(first.steps.find((x) => x.kind === 'critic')?.mismatches[0]).toMatchObject({ value: '62.6%', closest_ref: 'K1' })
    expect(first.transitions.at(-1)).toMatchObject({ kind: 'critic', passed: false })
    expect(s.iterations[1].jump).toBeNull()
    expect(s.iterations[1].steps.find((x) => x.kind === 'critic')?.state).toBe('done')
    expect(s.status).toBe('done')
  })

  it('draft_reset archives draft v1 and starts an empty v2 buffer', () => {
    const events = criticFailThenPassStream()
    const resetIdx = events.findIndex((e) => e.event === 'draft_reset')
    const before = reduceEvents(events.slice(0, resetIdx))
    expect(before.draft).toEqual({ version: 1, text: 'CAP-301 accounts for 62.6% of downtime.' })
    const after = reduceEvents(events.slice(0, resetIdx + 1))
    expect(after.archivedDrafts).toEqual([
      { version: 1, text: 'CAP-301 accounts for 62.6% of downtime.', reason: 'critic: 1 unsupported number', iteration: 1 },
    ])
    expect(after.draft).toEqual({ version: 2, text: '' })
    expect(after.iterations[0].jump?.reason).toBe('critic: 1 unsupported number')
  })

  it('final replaces the streamed buffer with the authoritative answer', () => {
    const s = reduceEvents(criticFailThenPassStream())
    expect(s.draft.version).toBe(2)
    expect(s.draft.text).toBe(s.final?.answer)
    expect(s.archivedDrafts).toHaveLength(1)
  })

  it('tokens append to the current draft version', () => {
    const events = successStream()
    const idx = events.findIndex((e) => e.event === 'token')
    const s = reduceEvents(events.slice(0, idx + 2))
    expect(s.draft.text).toBe('Line 3 stops are dominated by capper torque drift.')
  })

  it('refusal ends at the refuse step with a failed gate transition and no critic', () => {
    const s = reduceEvents(refusalStream())
    expect(s.status).toBe('refused')
    const steps = s.iterations[0].steps
    expect(steps.at(-1)).toMatchObject({ kind: 'refuse', state: 'done' })
    expect(steps.some((x) => x.kind === 'draft' || x.kind === 'critic' || x.kind === 'respond')).toBe(false)
    expect(s.iterations[0].transitions).toEqual([expect.objectContaining({ kind: 'gate', passed: false })])
    expect(s.final?.refused).toBe(true)
    expect(s.confidence).toBeNull()
    expect(isTerminal(s)).toBe(true)
  })

  it('error marks the active step failed, keeps the error and ends in error status', () => {
    const s = reduceEvents(errorStream())
    expect(s.status).toBe('error')
    expect(s.error).toMatchObject({ code: 'llm_rate_limited', retryable: true })
    expect(tool(s, 1, 's1').state).toBe('failed')
    expect(s.final).toBeNull()
    expect(s.durationMs).toBeGreaterThan(0)
  })

  it('failed tool_result with ok=false marks only that step failed', () => {
    const events = successStream().map((e): SseEvent =>
      e.event === 'tool_result' && e.data.step_id === 'q1'
        ? { ...e, data: { ...e.data, ok: false, error: 'timeout' } }
        : e)
    const s = reduceEvents(events)
    expect(tool(s, 1, 'q1')).toMatchObject({ state: 'failed', error: 'timeout' })
    expect(tool(s, 1, 's1').state).toBe('done')
  })

  it('replay keeps the demo flag and notice', () => {
    const s = reduceEvents(replayStream())
    expect(s.demoReplay).toBe(true)
    expect(s.notices).toHaveLength(1)
    expect(s.notices[0].code).toBe('replay_fallback')
    expect(s.status).toBe('done')
  })

  it('ignores unknown events and events from another run', () => {
    const events = successStream()
    const unknown = { event: 'telemetry', id: '99', data: { run_id: RUN_ID, seq: 999, ts: events[0].data.ts } } as unknown as SseEvent
    const stranger: SseEvent = { event: 'done', id: '1', data: { run_id: 'other', seq: 500, ts: events[0].data.ts, status: 'error' } }
    const base = reduceEvents(events.slice(0, 5))
    expect(timelineReducer(base, unknown)).toBe(base)
    expect(timelineReducer(base, stranger)).toBe(base)
    expect(reduceEvents([unknown], initialTimelineState)).toBe(initialTimelineState)
  })

  it('ignores duplicate or out-of-order frames and events before run_start', () => {
    const events = successStream()
    const base = reduceEvents(events.slice(0, 4))
    expect(timelineReducer(base, events[3])).toBe(base)
    expect(timelineReducer(initialTimelineState, events[1])).toBe(initialTimelineState)
  })

  it('a new run_start resets the state', () => {
    const s = reduceEvents([...criticFailThenPassStream(), ...successStream().slice(0, 1)])
    expect(s.status).toBe('running')
    expect(s.iterations).toHaveLength(0)
    expect(s.archivedDrafts).toHaveLength(0)
  })

  it('does not mutate the previous state', () => {
    const events = successStream()
    const base = reduceEvents(events.slice(0, 6))
    const snapshot = JSON.stringify(base)
    reduceEvents(events.slice(6), base)
    expect(JSON.stringify(base)).toBe(snapshot)
  })
})

describe('layoutPlanSteps', () => {
  it('puts independent steps on separate rails of wave 0 and dependents in later waves', () => {
    const l = layoutPlanSteps([
      { id: 'a', tool: 'search_docs', args: { query: 'abc' }, depends_on: [] },
      { id: 'b', tool: 'query_records', args: { query_name: 'x', params: {} }, depends_on: [] },
      { id: 'c', tool: 'compute_stats', args: { dataset: 'b', op: 'count' }, depends_on: ['b'] },
    ])
    expect(l.get('a')).toEqual({ wave: 0, rail: 0 })
    expect(l.get('b')).toEqual({ wave: 0, rail: 1 })
    expect(l.get('c')).toEqual({ wave: 1, rail: 0 })
  })
})
