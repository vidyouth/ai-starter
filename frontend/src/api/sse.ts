import { API_URL, toApiException } from './client'
import type { ChatRequest, SseEventMap, SseEventName } from './types'

export interface RawSseFrame {
  event: string
  id: string | null
  data: string
}

/**
 * Incremental SSE parser. Feed decoded text chunks of any size (frames may be
 * split anywhere); returns the frames completed by each chunk.
 * Handles CRLF/LF/CR line endings, multi-line data, comment lines (": ping")
 * and the optional single space after the colon.
 */
export class SseParser {
  private buffer = ''
  private event = ''
  private id: string | null = null
  private data: string[] = []
  private skipLf = false

  push(chunk: string): RawSseFrame[] {
    const frames: RawSseFrame[] = []
    // A CR at the end of the previous chunk may be the first half of a CRLF.
    if (this.skipLf && chunk.startsWith('\n')) chunk = chunk.slice(1)
    this.skipLf = false
    this.buffer += chunk
    this.skipLf = this.buffer.endsWith('\r')

    const lines = this.buffer.split(/\r\n|\n|\r/)
    // The last element is an incomplete line (empty when the buffer ended on a terminator).
    this.buffer = lines.pop() ?? ''
    for (const line of lines) {
      const frame = this.line(line)
      if (frame) frames.push(frame)
    }
    return frames
  }

  private line(line: string): RawSseFrame | null {
    if (line === '') {
      if (this.data.length === 0) {
        this.event = ''
        return null
      }
      const frame: RawSseFrame = {
        event: this.event || 'message',
        id: this.id,
        data: this.data.join('\n'),
      }
      this.event = ''
      this.data = []
      return frame
    }
    if (line.startsWith(':')) return null // comment / keep-alive ping
    const idx = line.indexOf(':')
    const field = idx === -1 ? line : line.slice(0, idx)
    let value = idx === -1 ? '' : line.slice(idx + 1)
    if (value.startsWith(' ')) value = value.slice(1)
    if (field === 'event') this.event = value
    else if (field === 'data') this.data.push(value)
    else if (field === 'id') this.id = value
    return null
  }
}

/** Async-iterate raw frames from a byte stream. */
export async function* parseSseStream(
  stream: ReadableStream<Uint8Array>,
): AsyncGenerator<RawSseFrame> {
  const reader = stream.getReader()
  const decoder = new TextDecoder()
  const parser = new SseParser()
  try {
    for (;;) {
      const { done, value } = await reader.read()
      if (done) break
      for (const frame of parser.push(decoder.decode(value, { stream: true }))) yield frame
    }
    const tail = decoder.decode()
    if (tail) for (const frame of parser.push(tail)) yield frame
  } finally {
    reader.releaseLock()
  }
}

export type SseEvent = {
  [K in SseEventName]: { event: K; id: string | null; data: SseEventMap[K] }
}[SseEventName]

const EVENT_NAMES: ReadonlySet<string> = new Set<SseEventName>([
  'run_start', 'node_start', 'node_end', 'plan', 'tool_call', 'tool_result', 'token',
  'draft_reset', 'critic', 'notice', 'final', 'error', 'done',
])

/** Parse frames into typed events. Unknown event names and malformed JSON are skipped. */
export async function* parseSseEvents(
  stream: ReadableStream<Uint8Array>,
): AsyncGenerator<SseEvent> {
  for await (const frame of parseSseStream(stream)) {
    if (!EVENT_NAMES.has(frame.event)) continue
    let data: unknown
    try {
      data = JSON.parse(frame.data)
    } catch {
      continue
    }
    yield { event: frame.event, id: frame.id, data } as SseEvent
  }
}

/**
 * POST /api/chat and stream typed events. Abort via the signal (panel unmount or Stop);
 * an abort ends the generator quietly. Pre-stream failures throw ApiException.
 */
export async function* streamChat(
  req: ChatRequest,
  signal?: AbortSignal,
): AsyncGenerator<SseEvent> {
  let res: Response
  try {
    res = await fetch(new URL('/api/chat', API_URL).toString(), {
      method: 'POST',
      signal,
      headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
      body: JSON.stringify(req),
    })
  } catch (e) {
    if (signal?.aborted) return
    throw e
  }
  if (!res.ok) throw await toApiException(res)
  if (!res.body) return
  try {
    yield* parseSseEvents(res.body)
  } catch (e) {
    if (signal?.aborted) return
    throw e
  }
}
