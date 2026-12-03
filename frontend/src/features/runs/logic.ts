import type { SseEvent } from '@/api/sse'
import type { RunDetail, RunSummary } from '@/api/types'
import { initialTimelineState, reduceEvents } from '@/features/timeline/reducer'
import type { TimelineState } from '@/features/timeline/types'

/** True for the `{ run_id, seq, ts }` envelope every stored event data carries. */
function hasEnvelope(data: unknown): boolean {
  if (typeof data !== 'object' || data === null) return false
  const d = data as Record<string, unknown>
  return typeof d.run_id === 'string' && typeof d.seq === 'number' && typeof d.ts === 'string'
}

/**
 * Stored trace -> the same SseEvent shape the live stream produces, so the timeline reducer
 * replays it unchanged. Entries without the envelope are dropped rather than guessed at.
 */
export function toSseEvents(events: RunDetail['events']): SseEvent[] {
  return events
    .filter((e) => hasEnvelope(e.data))
    .map((e) => {
      const seq = (e.data as { seq: number }).seq
      return { event: e.event, id: String(seq), data: e.data } as unknown as SseEvent // event name and payload pair up on the server
    })
}

/** Replays a stored run. Stored traces have no token events: the answer comes from the run, not the draft. */
export function replayRun(detail: RunDetail): TimelineState {
  return reduceEvents(toSseEvents(detail.events), initialTimelineState)
}

export function runAnswer(detail: RunDetail): string {
  return detail.answer ?? detail.final?.answer ?? ''
}

export function formatWhen(iso: string): string {
  const t = new Date(iso)
  if (Number.isNaN(t.getTime())) return '-'
  const day = t.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })
  const time = t.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', hour12: false })
  return `${day}, ${time}`
}

export function formatLatency(ms: number | null): string {
  return ms === null ? '-' : `${(ms / 1000).toFixed(1)} s`
}

export type StatusTone = 'ok' | 'bad' | 'muted' | 'live'

/** One word for the run outcome; a refused run finished normally but declined to answer. */
export function runStatus(run: Pick<RunSummary, 'status' | 'refused'>): { label: string; tone: StatusTone } {
  switch (run.status) {
    case 'running': return { label: 'Running', tone: 'live' }
    case 'error': return { label: 'Failed', tone: 'bad' }
    case 'cancelled': return { label: 'Stopped', tone: 'muted' }
    default: return run.refused ? { label: 'Declined', tone: 'muted' } : { label: 'Answered', tone: 'ok' }
  }
}
