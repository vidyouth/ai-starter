// TODO(stub): dev-only fixture viewer for the agent timeline (T50). Remove this page and its route in App.tsx before M2 verify.
import { useMemo } from 'react'
import { useSearchParams } from 'react-router-dom'
import type { SseEvent } from '@/api/sse'
import { Button } from '@/components/ui/button'
import { AgentTimeline } from '@/features/timeline/agent-timeline'
import {
  criticFailThenPassStream, errorStream, refusalStream, replayStream, successStream,
} from '@/features/timeline/fixtures'
import { reduceEvents } from '@/features/timeline/reducer'

const FIXTURES: Record<string, { label: string; build: () => SseEvent[] }> = {
  success: { label: 'Success', build: successStream },
  'critic-fail': { label: 'Critic fail, then pass', build: criticFailThenPassStream },
  refusal: { label: 'Refusal', build: refusalStream },
  error: { label: 'Error', build: errorStream },
  replay: { label: 'Demo replay', build: replayStream },
}

export default function DevTimeline() {
  const [params, setParams] = useSearchParams()
  const key = params.get('f') && params.get('f')! in FIXTURES ? params.get('f')! : 'critic-fail'
  const events = useMemo(() => FIXTURES[key].build(), [key])
  const requested = Number(params.get('n'))
  const count = Number.isInteger(requested) && requested > 0 ? Math.min(requested, events.length) : events.length
  const archived = params.get('archived') === '1'
  const state = useMemo(() => reduceEvents(events.slice(0, count)), [events, count])

  const set = (patch: Record<string, string | null>) => {
    const next = new URLSearchParams(params)
    for (const [k, v] of Object.entries(patch)) {
      if (v === null) next.delete(k)
      else next.set(k, v)
    }
    setParams(next, { replace: true })
  }

  return (
    <div className="min-h-screen bg-base p-4 text-ink md:p-6">
      <div className="mx-auto flex max-w-[760px] flex-col gap-4 md:flex-row md:gap-6">
        <div className="flex flex-col gap-3 md:w-[300px] md:shrink-0">
          <div>
            <h1 className="text-title">Timeline fixtures</h1>
            <p className="text-caption text-ink-muted">Dev only. Static events from fixtures.ts.</p>
          </div>
          <div className="flex flex-wrap gap-2" role="group" aria-label="Fixture">
            {Object.entries(FIXTURES).map(([k, f]) => (
              <Button
                key={k} type="button" size="sm" variant="outline" aria-pressed={k === key}
                className={k === key ? 'border-agent text-ink' : 'text-ink-2'}
                onClick={() => set({ f: k, n: null })}
              >
                {f.label}
              </Button>
            ))}
          </div>
          <label className="flex flex-col gap-1 text-caption text-ink-2">
            Events applied: {count} of {events.length}
            <input
              type="range" min={1} max={events.length} value={count} className="accent-[var(--color-agent)]"
              onChange={(e) => set({ n: e.target.value })}
            />
          </label>
          <label className="flex items-center gap-2 text-caption text-ink-2">
            <input
              type="checkbox" checked={archived} className="accent-[var(--color-agent)]"
              onChange={(e) => set({ archived: e.target.checked ? '1' : null })}
            />
            Show as older run (collapsed)
          </label>
        </div>
        <div className="w-full max-w-[400px] md:flex-1" data-testid="timeline-host">
          <AgentTimeline state={state} archived={archived} onReplay={() => set({ n: null })} />
        </div>
      </div>
    </div>
  )
}
