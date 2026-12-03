// @vitest-environment jsdom
import { act, renderHook, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiException } from '@/api/client'
import type { SseEvent } from '@/api/sse'
import type { ChatRequest } from '@/api/types'
import { criticFailThenPassStream, errorStream, successStream } from '@/features/timeline/fixtures'
import { initialTimelineState } from '@/features/timeline/reducer'
import { toHistory, useChatStream, type ChatMessage, type ChatStreamFn } from './use-chat-stream'

const base = { run_id: 'r1', seq: 1, ts: '2026-12-02T10:00:00Z' }
const ev = <K extends SseEvent['event']>(event: K, data: Extract<SseEvent, { event: K }>['data']) =>
  ({ event, id: null, data }) as SseEvent
const runStart = (demo = false) =>
  ev('run_start', {
    ...base, mode: 'direct', provider: 'gemini', model: 'm', model_cheap: 'm', demo_replay: demo, fault_injection: false,
  })
const token = (text: string) => ev('token', { ...base, text, draft_version: 1 })
const final = (answer: string, demo = false) =>
  ev('final', {
    ...base, answer, refused: false, refusal_reason: null, citations: [], data_refs: [], stats: [],
    confidence: null, critic: null, iterations: 1, latency_ms: 1234, first_token_ms: 1000,
    demo_replay: demo, usage: { input_tokens: 1, output_tokens: 1, llm_calls: 1, cached_calls: 0 },
  })
const done = () => ev('done', { ...base, status: 'ok' })

async function* script(events: SseEvent[]) {
  for (const e of events) yield e
}

beforeEach(() => {
  vi.stubGlobal('requestAnimationFrame', (cb: FrameRequestCallback) => setTimeout(() => cb(0), 0))
  vi.stubGlobal('cancelAnimationFrame', (id: number) => clearTimeout(id))
})
afterEach(() => vi.unstubAllGlobals())

describe('useChatStream', () => {
  it('batches tokens and replaces the buffer with final.answer', async () => {
    const fn: ChatStreamFn = () => script([runStart(), token('Hel'), token('lo'), final('Hello, **world**'), done()])
    const { result } = renderHook(() => useChatStream(fn))
    act(() => result.current.send('  hi  '))
    expect(result.current.messages[0]).toMatchObject({ role: 'user', content: 'hi' })
    await waitFor(() => expect(result.current.running).toBe(false))
    expect(result.current.messages[1]).toMatchObject({
      status: 'done', content: 'Hello, **world**', latencyMs: 1234, replay: false,
    })
  })

  it('shows thinking until the first token, then streams the buffer', async () => {
    let release: () => void = () => {}
    const gate = new Promise<void>((r) => (release = r))
    const fn: ChatStreamFn = async function* () {
      yield runStart()
      await gate
      yield token('partial')
      await new Promise((r) => setTimeout(r, 400))
      yield final('partial answer')
    }
    const { result } = renderHook(() => useChatStream(fn))
    act(() => result.current.send('q'))
    await waitFor(() => expect(result.current.messages).toHaveLength(2))
    expect(result.current.messages[1].status).toBe('thinking')
    release()
    await waitFor(() => expect(result.current.messages[1]).toMatchObject({ status: 'streaming', content: 'partial' }))
    await waitFor(() => expect(result.current.messages[1].status).toBe('done'))
  })

  it('flags replayed answers', async () => {
    const fn: ChatStreamFn = () => script([runStart(true), final('a', true), done()])
    const { result } = renderHook(() => useChatStream(fn))
    act(() => result.current.send('q'))
    await waitFor(() => expect(result.current.running).toBe(false))
    expect(result.current.messages[1].replay).toBe(true)
  })

  it('surfaces stream error events and retries the same question', async () => {
    const calls: ChatRequest[] = []
    let attempt = 0
    const fn: ChatStreamFn = (req) => {
      calls.push(req)
      attempt++
      return attempt === 1
        ? script([
            runStart(),
            ev('error', { ...base, code: 'llm_error', message: 'Model failed', retryable: true, node: null }),
            done(),
          ])
        : script([runStart(), final('ok now'), done()])
    }
    const { result } = renderHook(() => useChatStream(fn))
    act(() => result.current.send('why?'))
    await waitFor(() => expect(result.current.messages[1].status).toBe('error'))
    expect(result.current.messages[1].error).toEqual({ message: 'Model failed', retryable: true })
    act(() => result.current.retry())
    await waitFor(() => expect(result.current.messages[1].status).toBe('done'))
    expect(result.current.messages).toHaveLength(2)
    expect(calls.map((c) => c.message)).toEqual(['why?', 'why?'])
    expect(calls[1].mode).toBe('agent')
  })

  it('maps pre-stream ApiException and dropped connections to errors', async () => {
    const failing: ChatStreamFn = async function* () {
      yield* []
      throw new ApiException(503, 'internal_error', 'down')
    }
    const a = renderHook(() => useChatStream(failing))
    act(() => a.result.current.send('q'))
    await waitFor(() => expect(a.result.current.messages[1].status).toBe('error'))
    expect(a.result.current.messages[1].error?.message).toBe('The language model is unavailable.')

    const truncated: ChatStreamFn = () => script([runStart(), token('x')])
    const b = renderHook(() => useChatStream(truncated))
    act(() => b.result.current.send('q'))
    await waitFor(() => expect(b.result.current.messages[1].status).toBe('error'))
    expect(b.result.current.messages[1].error?.retryable).toBe(true)
  })

  it('aborts on stop and keeps the partial answer', async () => {
    let seen: AbortSignal | undefined
    const fn: ChatStreamFn = async function* (_req, signal) {
      seen = signal
      yield token('part')
      await new Promise<void>((resolve) => signal?.addEventListener('abort', () => resolve()))
    }
    const { result } = renderHook(() => useChatStream(fn))
    act(() => result.current.send('q'))
    await waitFor(() => expect(result.current.messages[1].content).toBe('part'))
    act(() => result.current.stop())
    await waitFor(() => expect(result.current.running).toBe(false))
    expect(seen?.aborted).toBe(true)
    expect(result.current.messages[1]).toMatchObject({ status: 'stopped', content: 'part' })
  })

  it('aborts the request on unmount and ignores sends while running', () => {
    let seen: AbortSignal | undefined
    let calls = 0
    const fn: ChatStreamFn = async function* (_req, signal) {
      calls++
      seen = signal
      yield* []
      await new Promise<void>((resolve) => signal?.addEventListener('abort', () => resolve()))
    }
    const { result, unmount } = renderHook(() => useChatStream(fn))
    act(() => result.current.send('one'))
    act(() => result.current.send('two'))
    expect(calls).toBe(1)
    unmount()
    expect(seen?.aborted).toBe(true)
  })
})

describe('useChatStream agent mode', () => {
  const scripted = (events: SseEvent[]): ChatStreamFn => () => script(events)

  it('sends mode agent explicitly and the fault option only when switched on', async () => {
    const calls: ChatRequest[] = []
    const fn: ChatStreamFn = (req) => {
      calls.push(req)
      return script(successStream())
    }
    const off = renderHook(() => useChatStream(fn))
    act(() => off.result.current.send('q'))
    await waitFor(() => expect(off.result.current.running).toBe(false))
    const on = renderHook(() => useChatStream(fn, { faultInjection: true }))
    act(() => on.result.current.send('q'))
    await waitFor(() => expect(on.result.current.running).toBe(false))
    expect(calls[0]).toMatchObject({ mode: 'agent' })
    expect(calls[0].options).toBeUndefined()
    expect(calls[1].options).toEqual({ fault_injection: true })
  })

  it('keeps the run timeline on the message and the final answer with its confidence', async () => {
    const { result } = renderHook(() => useChatStream(scripted(successStream())))
    act(() => result.current.send('q'))
    await waitFor(() => expect(result.current.running).toBe(false))
    const m = result.current.messages[1]
    expect(m.status).toBe('done')
    expect(m.timeline.status).toBe('done')
    expect(m.timeline.iterations).toHaveLength(1)
    expect(m.final?.confidence?.band).toBe('high')
  })

  it('critic fail yields the jump, archives draft v1 and restarts the live buffer', async () => {
    const { result } = renderHook(() => useChatStream(scripted(criticFailThenPassStream())))
    act(() => result.current.send('q'))
    await waitFor(() => expect(result.current.running).toBe(false))
    const { timeline, content } = result.current.messages[1]
    expect(timeline.iterations).toHaveLength(2)
    expect(timeline.iterations[0].jump).toMatchObject({ to: 'plan', fromIteration: 1, toIteration: 2 })
    expect(timeline.archivedDrafts).toHaveLength(1)
    expect(timeline.archivedDrafts[0]).toMatchObject({ version: 1, text: 'CAP-301 accounts for 62.6% of downtime.' })
    expect(content).not.toContain('62.6%')
    expect(content).toContain('41.7%')
  })

  it('draft_reset empties the streamed text before the next draft arrives', async () => {
    const events = criticFailThenPassStream()
    const resetAt = events.findIndex((e) => e.event === 'draft_reset')
    let release: () => void = () => {}
    const gate = new Promise<void>((r) => (release = r))
    const fn: ChatStreamFn = async function* () {
      yield* events.slice(0, resetAt + 1)
      await gate
    }
    const { result } = renderHook(() => useChatStream(fn))
    act(() => result.current.send('q'))
    await waitFor(() => expect(result.current.messages[1].timeline.archivedDrafts).toHaveLength(1))
    expect(result.current.messages[1].content).toBe('')
    release()
    await waitFor(() => expect(result.current.running).toBe(false))
  })

  it('reports only fault_injected and give_up notices', async () => {
    const events = successStream()
    const [start, ...rest] = events
    const notice = (code: 'fault_injected' | 'cache_hit' | 'give_up', seq: number) =>
      ev('notice', {
        run_id: start.data.run_id, seq, ts: start.data.ts, level: 'warning', code, message: code,
      })
    const withNotices = [start, notice('fault_injected', 0.1), notice('cache_hit', 0.2), notice('give_up', 0.3), ...rest]
    const onNotice = vi.fn()
    const { result } = renderHook(() => useChatStream(scripted(withNotices), { onNotice }))
    act(() => result.current.send('q'))
    await waitFor(() => expect(result.current.running).toBe(false))
    expect(onNotice.mock.calls.map(([n]) => n.code)).toEqual(['fault_injected', 'give_up'])
  })

  it('shows the forbidden_option stream error without a retry offer', async () => {
    const events: SseEvent[] = [
      ev('error', { ...base, code: 'forbidden_option', message: 'Fault injection is not enabled on this server.', retryable: false, node: null }),
      ev('done', { ...base, seq: 2, status: 'error' }),
    ]
    const { result } = renderHook(() => useChatStream(scripted(events), { faultInjection: true }))
    act(() => result.current.send('q'))
    await waitFor(() => expect(result.current.running).toBe(false))
    expect(result.current.messages[1]).toMatchObject({
      status: 'error',
      error: { message: 'Fault injection is not enabled on this server.', retryable: false },
    })
  })

  it('marks the run cancelled when Stop aborts a live run', async () => {
    const events = errorStream().slice(0, 4)
    const fn: ChatStreamFn = async function* (_req, signal) {
      yield* events
      await new Promise<void>((resolve) => signal?.addEventListener('abort', () => resolve()))
    }
    const { result } = renderHook(() => useChatStream(fn))
    act(() => result.current.send('q'))
    await waitFor(() => expect(result.current.messages[1].timeline.status).toBe('running'))
    act(() => result.current.stop())
    await waitFor(() => expect(result.current.running).toBe(false))
    const m = result.current.messages[1]
    expect(m.status).toBe('stopped')
    expect(m.timeline.status).toBe('cancelled')
    expect(m.timeline.iterations.flatMap((i) => i.steps).some((s) => s.state === 'active')).toBe(false)
  })
})

describe('toHistory', () => {
  const m = (role: 'user' | 'assistant', content: string, status: ChatMessage['status'] = 'done'): ChatMessage => ({
    id: content + role, role, content, status, error: null, replay: false, latencyMs: null, final: null, timeline: initialTimelineState,
  })
  it('keeps completed pairs only', () => {
    const h = toHistory([m('user', 'a'), m('assistant', 'A'), m('user', 'b'), m('assistant', '', 'error'), m('user', 'c')])
    expect(h).toEqual([
      { role: 'user', content: 'a' },
      { role: 'assistant', content: 'A' },
    ])
  })
})
