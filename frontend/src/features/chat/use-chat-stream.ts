import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiException } from '@/api/client'
import { streamChat, type SseEvent } from '@/api/sse'
import type { ChatMode, ChatRequest, ChatTurn, FinalEvent, NoticeEvent } from '@/api/types'
import { cancelTimeline, initialTimelineState, timelineReducer } from '@/features/timeline/reducer'
import type { TimelineState } from '@/features/timeline/types'

export type AssistantStatus = 'thinking' | 'streaming' | 'done' | 'stopped' | 'error'

export interface ChatFailure {
  message: string
  retryable: boolean
}

export interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  /** Assistant only. */
  status: AssistantStatus
  error: ChatFailure | null
  /** True when the answer came from a recorded run (DEMO_MODE or replay fallback). */
  replay: boolean
  latencyMs: number | null
  /** Assistant only: the final event (citations, data refs, stats) once the answer is done. */
  final: FinalEvent | null
  /** Assistant only: this answer's agent run (idle until run_start arrives, e.g. in rag/direct mode). */
  timeline: TimelineState
}

export interface ChatStreamOptions {
  /** Sent explicitly; the server default is `agent`. */
  mode?: ChatMode
  /** Ask the server to inject a fault (rejected with `forbidden_option` unless the server allows it). */
  faultInjection?: boolean
  /** Called for user-facing notices (fault_injected, give_up). */
  onNotice?: (notice: NoticeEvent) => void
}

export type ChatStreamFn = (req: ChatRequest, signal?: AbortSignal) => AsyncGenerator<SseEvent>

const MAX_HISTORY_TURNS = 10
const MAX_TURN_CHARS = 4000
let nextId = 0
const newId = (): string => `m${++nextId}`

function userMessage(content: string): ChatMessage {
  return { id: newId(), role: 'user', content, status: 'done', error: null, replay: false, latencyMs: null, final: null, timeline: initialTimelineState }
}

function assistantMessage(): ChatMessage {
  return { id: newId(), role: 'assistant', content: '', status: 'thinking', error: null, replay: false, latencyMs: null, final: null, timeline: initialTimelineState }
}

/** Completed user/assistant pairs only; a failed or empty answer is not context. */
export function toHistory(messages: ChatMessage[]): ChatTurn[] {
  const turns: ChatTurn[] = []
  for (let i = 0; i + 1 < messages.length; i += 2) {
    const q = messages[i]
    const a = messages[i + 1]
    if (q.role !== 'user' || a.role !== 'assistant') continue
    if ((a.status !== 'done' && a.status !== 'stopped') || a.content.trim() === '') continue
    turns.push({ role: 'user', content: q.content.slice(0, MAX_TURN_CHARS) })
    turns.push({ role: 'assistant', content: a.content.slice(0, MAX_TURN_CHARS) })
  }
  return turns.slice(-MAX_HISTORY_TURNS)
}

function describeError(e: unknown): ChatFailure {
  if (e instanceof ApiException) {
    return {
      message: e.status === 503 ? 'The language model is unavailable.' : e.message,
      retryable: e.status >= 500,
    }
  }
  return { message: "Can't reach the server.", retryable: true }
}

const TOAST_NOTICES: ReadonlySet<NoticeEvent['code']> = new Set(['fault_injected', 'give_up'])

/**
 * Chat over POST /api/chat (default mode `agent`). Every event also feeds the timeline reducer, so each assistant
 * message carries its own run. Tokens are buffered and flushed once per animation frame; `draft_reset` restarts the
 * buffer; `final.answer` replaces it; Stop and unmount abort the request.
 */
export function useChatStream(streamFn: ChatStreamFn = streamChat, options: ChatStreamOptions = {}) {
  const { mode = 'agent', faultInjection = false } = options
  const onNoticeRef = useRef(options.onNotice)
  useEffect(() => {
    onNoticeRef.current = options.onNotice
  })
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const messagesRef = useRef<ChatMessage[]>([])
  const abortRef = useRef<AbortController | null>(null)
  const [running, setRunning] = useState(false)

  const commit = useCallback((next: ChatMessage[]) => {
    messagesRef.current = next
    setMessages(next)
  }, [])

  const patch = useCallback((id: string, fields: Partial<ChatMessage>) => {
    commit(messagesRef.current.map((m) => (m.id === id ? { ...m, ...fields } : m)))
  }, [commit])

  const run = useCallback(
    async (text: string, base: ChatMessage[]) => {
      const ac = new AbortController()
      abortRef.current = ac
      const assistant = assistantMessage()
      commit([...base, assistant])
      setRunning(true)

      let buffer = ''
      let timeline = initialTimelineState
      let raf = 0
      let replay = false
      let terminal = false
      const flush = () => {
        raf = 0
        patch(assistant.id, { content: buffer, status: buffer ? 'streaming' : 'thinking', timeline })
      }
      const cancelFrame = () => {
        if (raf) cancelAnimationFrame(raf)
        raf = 0
      }

      try {
        const req: ChatRequest = { message: text, history: toHistory(base.slice(0, -1)), mode }
        if (faultInjection) req.options = { fault_injection: true }
        for await (const ev of streamFn(req, ac.signal)) {
          timeline = timelineReducer(timeline, ev)
          if (ev.event !== 'token') patch(assistant.id, { timeline })
          if (ev.event === 'token') {
            buffer += ev.data.text
            if (!raf) raf = requestAnimationFrame(flush)
          } else if (ev.event === 'draft_reset') {
            buffer = ''
          } else if (ev.event === 'run_start') {
            replay = replay || ev.data.demo_replay
          } else if (ev.event === 'notice') {
            if (ev.data.code === 'replay_fallback') replay = true
            if (TOAST_NOTICES.has(ev.data.code)) onNoticeRef.current?.(ev.data)
          } else if (ev.event === 'final') {
            terminal = true
            cancelFrame()
            patch(assistant.id, {
              content: ev.data.answer,
              status: 'done',
              replay: replay || ev.data.demo_replay,
              latencyMs: ev.data.latency_ms,
              final: ev.data,
              timeline,
            })
          } else if (ev.event === 'error') {
            terminal = true
            cancelFrame()
            patch(assistant.id, {
              content: buffer,
              status: 'error',
              replay,
              timeline,
              error: { message: ev.data.message, retryable: ev.data.retryable },
            })
          }
        }
        cancelFrame()
        if (abortRef.current !== ac) return
        if (ac.signal.aborted) {
          patch(assistant.id, { content: buffer, status: 'stopped', replay, timeline: cancelTimeline(timeline) })
        } else if (!terminal) {
          patch(assistant.id, {
            content: buffer,
            timeline,
            status: 'error',
            error: { message: 'The connection closed before the answer finished.', retryable: true },
          })
        }
      } catch (e) {
        cancelFrame()
        if (abortRef.current !== ac) return
        if (ac.signal.aborted) patch(assistant.id, { content: buffer, status: 'stopped', replay, timeline: cancelTimeline(timeline) })
        else patch(assistant.id, { content: buffer, status: 'error', timeline, error: describeError(e) })
      } finally {
        if (abortRef.current === ac) {
          abortRef.current = null
          setRunning(false)
        }
      }
    },
    [commit, patch, streamFn, mode, faultInjection],
  )

  const send = useCallback(
    (raw: string) => {
      const text = raw.trim()
      if (!text || abortRef.current) return
      void run(text, [...messagesRef.current, userMessage(text)])
    },
    [run],
  )

  const stop = useCallback(() => abortRef.current?.abort(), [])

  /** Re-ask the last question, replacing the failed answer. */
  const retry = useCallback(() => {
    if (abortRef.current) return
    const current = messagesRef.current
    const last = current[current.length - 1]
    const question = current[current.length - 2]
    if (last?.role !== 'assistant' || last.status !== 'error' || question?.role !== 'user') return
    void run(question.content, current.slice(0, -1))
  }, [run])

  const reset = useCallback(() => {
    abortRef.current?.abort()
    abortRef.current = null
    setRunning(false)
    commit([])
  }, [commit])

  useEffect(
    () => () => {
      abortRef.current?.abort()
    },
    [],
  )

  return { messages, running, send, stop, retry, reset }
}
