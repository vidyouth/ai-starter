import { afterEach, describe, expect, it, vi } from 'vitest'
import { SseParser, parseSseEvents, parseSseStream, streamChat } from './sse'
import type { RawSseFrame } from './sse'

const enc = new TextEncoder()

function streamOf(chunks: string[], opts: { hang?: boolean; signal?: AbortSignal } = {}) {
  let i = 0
  return new ReadableStream<Uint8Array>({
    pull(controller) {
      if (i < chunks.length) {
        controller.enqueue(enc.encode(chunks[i++]))
      } else if (opts.hang) {
        return new Promise<void>((_, reject) => {
          opts.signal?.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')))
        })
      } else {
        controller.close()
      }
    },
  })
}

async function collect<T>(gen: AsyncGenerator<T>): Promise<T[]> {
  const out: T[] = []
  for await (const v of gen) out.push(v)
  return out
}

const FRAME = 'event: token\nid: 12\ndata: {"text":"hi"}\n\n'

describe('SseParser', () => {
  it('parses a complete frame', () => {
    expect(new SseParser().push(FRAME)).toEqual<RawSseFrame[]>([
      { event: 'token', id: '12', data: '{"text":"hi"}' },
    ])
  })

  it('handles frames split at every possible byte boundary', () => {
    const text = FRAME + 'event: done\nid: 13\ndata: {"status":"ok"}\n\n'
    for (let cut = 1; cut < text.length; cut++) {
      const p = new SseParser()
      const frames = [...p.push(text.slice(0, cut)), ...p.push(text.slice(cut))]
      expect(frames.map((f) => f.event)).toEqual(['token', 'done'])
      expect(frames[0].data).toBe('{"text":"hi"}')
    }
  })

  it('joins multi-line data with newlines', () => {
    const [f] = new SseParser().push('event: plan\ndata: {"a":\ndata: 1}\n\n')
    expect(f.data).toBe('{"a":\n1}')
  })

  it('ignores ping comments', () => {
    const p = new SseParser()
    expect(p.push(': ping\n\n')).toEqual([])
    expect(p.push(': ping\n' + FRAME)).toHaveLength(1)
  })

  it('handles CRLF, including a CR/LF split across chunks', () => {
    const p = new SseParser()
    const a = p.push('event: done\r')
    const b = p.push('\ndata: {}\r\n\r')
    const c = p.push('\n')
    expect([...a, ...b, ...c]).toEqual([{ event: 'done', id: null, data: '{}' }])
  })

  it('defaults the event name to message and tolerates a missing space', () => {
    expect(new SseParser().push('data:x\n\n')).toEqual([{ event: 'message', id: null, data: 'x' }])
  })

  it('does not emit a frame that has no data, and does not leak the event name', () => {
    const p = new SseParser()
    expect(p.push('event: token\n\n')).toEqual([])
    expect(p.push('data: x\n\n')[0].event).toBe('message')
  })
})

describe('parseSseStream / parseSseEvents', () => {
  it('reassembles frames split across stream chunks', async () => {
    const frames = await collect(parseSseStream(streamOf(['event: tok', 'en\nid: 1\nda', 'ta: {"text":"a"}\n', '\n'])))
    expect(frames).toEqual([{ event: 'token', id: '1', data: '{"text":"a"}' }])
  })

  it('decodes multi-byte characters split across chunks', async () => {
    const bytes = enc.encode('event: token\ndata: "é"\n\n')
    const cut = bytes.indexOf(0xc3) + 1
    const stream = new ReadableStream<Uint8Array>({
      start(c) {
        c.enqueue(bytes.slice(0, cut))
        c.enqueue(bytes.slice(cut))
        c.close()
      },
    })
    const [f] = await collect(parseSseStream(stream))
    expect(f.data).toBe('"é"')
  })

  it('yields typed events and skips unknown names and bad JSON', async () => {
    const events = await collect(
      parseSseEvents(
        streamOf([
          ': ping\n\n',
          'event: mystery\ndata: {}\n\n',
          'event: token\ndata: not json\n\n',
          'event: done\nid: 9\ndata: {"status":"ok","run_id":"r","seq":9,"ts":"t"}\n\n',
        ]),
      ),
    )
    expect(events).toHaveLength(1)
    expect(events[0].event).toBe('done')
    if (events[0].event === 'done') expect(events[0].data.status).toBe('ok')
  })
})

describe('streamChat', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('ends quietly when aborted mid-stream', async () => {
    const ctrl = new AbortController()
    vi.stubGlobal(
      'fetch',
      vi.fn((_url: string, init: RequestInit) =>
        Promise.resolve(new Response(streamOf([FRAME], { hang: true, signal: init.signal ?? undefined }), { status: 200 })),
      ),
    )
    const seen: string[] = []
    for await (const ev of streamChat({ message: 'hello' }, ctrl.signal)) {
      seen.push(ev.event)
      ctrl.abort()
    }
    expect(seen).toEqual(['token'])
  })

  it('returns without events when aborted before the request resolves', async () => {
    const ctrl = new AbortController()
    vi.stubGlobal(
      'fetch',
      vi.fn((_url: string, init: RequestInit) =>
        new Promise((_, reject) => {
          init.signal?.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')))
        }),
      ),
    )
    const p = collect(streamChat({ message: 'hello' }, ctrl.signal))
    ctrl.abort()
    expect(await p).toEqual([])
  })

  it('throws ApiException with the envelope for pre-stream errors', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(() =>
        Promise.resolve(
          new Response(JSON.stringify({ error: { code: 'llm_unavailable', message: 'No provider' } }), {
            status: 503,
            headers: { 'Content-Type': 'application/json' },
          }),
        ),
      ),
    )
    await expect(collect(streamChat({ message: 'hello' }))).rejects.toMatchObject({
      name: 'ApiException',
      status: 503,
      code: 'llm_unavailable',
      message: 'No provider',
    })
  })
})
