import { useEffect, useMemo, useState } from 'react'
import { Check, ChevronRight, CornerLeftUp, RotateCcw, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import {
  asText, collapsedSummary, compressRefs, formatAxis, formatMs, paramsText, runSummary,
  statusAnnouncement, stepDuration, stepLabel,
} from './labels'
import { allSteps } from './reducer'
import { StepInspector } from './step-inspector'
import { buildRows, type RailFlags, type Row } from './rows'
import type { ArchivedDraft, TimelineState, TimelineStep } from './types'
import './timeline.css'

export interface AgentTimelineProps {
  state: TimelineState
  /** Older run: renders as one expandable line instead of the full timeline. */
  archived?: boolean
  /** Shows a Replay button in the header when provided. */
  onReplay?: () => void
  /** Run detail: full-width layout (trace column 40%) and expandable tool arguments and results. */
  detail?: boolean
  className?: string
}

/** Elapsed ms since run_start while the run is live; drives the growing bar of the active step. */
function useRunClock(state: TimelineState): number {
  const [elapsed, setElapsed] = useState(0)
  const live = state.status === 'running'
  const startedAt = state.startedAtMs
  useEffect(() => {
    if (!live || startedAt === null) return
    const id = window.setInterval(() => setElapsed(Date.now() - startedAt), 250)
    return () => window.clearInterval(id)
  }, [live, startedAt])
  return elapsed
}

function axisMax(state: TimelineState, elapsed: number): number {
  const known = allSteps(state).reduce((m, s) => Math.max(m, s.endMs ?? s.startMs ?? 0), 0)
  return Math.max(state.durationMs ?? 0, known, state.status === 'running' ? elapsed : 0, 1)
}

export function AgentTimeline({ state, archived = false, onReplay, detail = false, className }: AgentTimelineProps) {
  const elapsed = useRunClock(state)
  const axis = axisMax(state, elapsed)
  const rows = useMemo(() => buildRows(state), [state])

  if (state.status === 'idle') {
    return (
      <div className={cn('rounded-panel border border-edge bg-well px-3 py-3 text-caption text-ink-muted', className)}>
        No agent run yet. Ask a question to see each step here.
      </div>
    )
  }

  const body = (
    <TimelineBody state={state} rows={rows} axis={axis} announce={!archived} onReplay={archived ? undefined : onReplay} detail={detail} />
  )

  if (!archived) {
    return (
      <section aria-label="Agent run" className={cn('sfc relative rounded-panel border border-edge bg-well px-3 pt-3 pb-2 shadow-well', detail && 'sfc-wide', className)}>
        {body}
      </section>
    )
  }

  return (
    <Collapsible className={cn('sfc group relative rounded-panel border border-edge bg-well shadow-well', detail && 'sfc-wide', className)}>
      <CollapsibleTrigger
        className="flex w-full items-center gap-2 rounded-panel px-3 py-2 text-left text-caption text-ink-2 outline-none hover:text-ink focus-visible:ring-2 focus-visible:ring-agent"
      >
        <ChevronRight aria-hidden className="size-3.5 shrink-0 transition-transform duration-[var(--duration-state)] group-data-[state=open]:rotate-90" />
        <span className="truncate">{collapsedSummary(state, axis)}</span>
      </CollapsibleTrigger>
      <CollapsibleContent className="px-3 pb-2">{body}</CollapsibleContent>
    </Collapsible>
  )
}

function TimelineBody({
  state, rows, axis, announce, onReplay, detail,
}: { state: TimelineState; rows: Row[]; axis: number; announce: boolean; onReplay?: () => void; detail: boolean }) {
  const running = state.status === 'running'
  const loading = running && rows.length === 0
  const lastStep = rows.findLast((r) => r.kind === 'step')
  const hasFailedStep = rows.some((r) => r.kind === 'step' && r.step.state === 'failed')

  return (
    <>
      {announce && (
        <p role="status" aria-live="polite" className="sr-only">{statusAnnouncement(state, axis)}</p>
      )}
      <div className="sfc-cols mb-1 items-end">
        <div className="col-span-full mb-1.5 flex flex-wrap items-baseline gap-2">
          <h3 className="text-data font-semibold text-ink">Agent run</h3>
          <span className="text-caption tabular-nums text-ink-muted">{runSummary(state, axis)}</span>
          {onReplay && (
            <Button type="button" variant="outline" size="xs" className="ml-auto border-control text-ink-2" onClick={onReplay}>
              <RotateCcw aria-hidden /> Replay
            </Button>
          )}
        </div>
        <div aria-hidden className="sfc-axis col-start-3 flex justify-between text-[11.5px] leading-4 tabular-nums text-ink-muted">
          <span>0 s</span>
          <span>{formatAxis(axis)}</span>
        </div>
      </div>

      {loading ? (
        <div className="space-y-3 py-2" aria-hidden>
          <Skeleton className="h-4 w-1/3" />
          <Skeleton className="h-4 w-2/3" />
          <Skeleton className="h-4 w-1/2" />
        </div>
      ) : (
        <ol className="m-0 list-none p-0">
          {rows.map((row) => <TimelineRow key={row.key} row={row} state={state} axis={axis} detail={detail} />)}
        </ol>
      )}

      {state.status === 'error' && state.error && !hasFailedStep && (
        <p className="mt-1 flex items-center gap-1.5 text-caption text-danger" role="alert">
          <X aria-hidden className="size-3.5" />
          {state.error.message}{state.error.retryable ? ' You can retry.' : ''}
        </p>
      )}
      {lastStep === undefined && !loading && state.status !== 'error' && (
        <p className="py-2 text-caption text-ink-muted">No steps recorded for this run.</p>
      )}
    </>
  )
}

function Rail({ flags, branch, lit }: { flags: RailFlags; branch?: 'b'; lit?: boolean }) {
  return (
    <span
      aria-hidden
      className="sfc-rail"
      data-branch={branch}
      data-lit={lit ?? flags.lit}
      data-half={flags.half && !branch}
      data-jump={flags.jump}
      data-start={flags.start}
      data-end={flags.end}
    />
  )
}

function TimelineRow({ row, state, axis, detail }: { row: Row; state: TimelineState; axis: number; detail: boolean }) {
  switch (row.kind) {
    case 'par':
      return (
        <li aria-hidden className="sfc-row sfc-cols sfc-par" data-on={row.on} data-edge={row.edge}>
          <div className="sfc-rl" />
          <div />
          <div className="sfc-trace" />
        </li>
      )
    case 'iteration':
      return (
        <li className="sfc-row sfc-cols sfc-iter">
          <div className="sfc-rl"><Rail flags={row.rail} /></div>
          <div className="sfc-tc text-caption">Iteration {row.n}</div>
          <div className="sfc-trace" aria-hidden />
        </li>
      )
    case 'transition':
      return (
        <li className="sfc-row sfc-cols sfc-tr" data-on data-tone={row.tone}>
          <div className="sfc-rl"><Rail flags={row.rail} /></div>
          <div className="sfc-tc text-caption">
            {row.jump && <CornerLeftUp aria-hidden className="size-3.5 shrink-0" />}
            {row.tone === 'ok' && <Check aria-hidden className="size-3.5 shrink-0 text-agent" />}
            {row.tone === 'bad' && !row.jump && <X aria-hidden className="size-3.5 shrink-0" />}
            <span>{row.label}</span>
          </div>
          <div className="sfc-trace" aria-hidden />
        </li>
      )
    case 'step':
      return <StepRow row={row} state={state} axis={axis} detail={detail} />
  }
}

function StepRow({ row, state, axis, detail }: { row: Extract<Row, { kind: 'step' }>; state: TimelineState; axis: number; detail: boolean }) {
  const { step } = row
  const dur = stepDuration(step)
  const bad = step.state === 'failed'
  const draftVersion = state.archivedDrafts.length > 0 || state.iterations.length > 1 ? ` v${row.iteration.n}` : ''
  const archived = step.kind === 'draft' ? state.archivedDrafts.find((d) => d.iteration === row.iteration.n) : undefined

  return (
    <li className="sfc-row sfc-cols sfc-step" data-state={step.state} data-kind={step.kind}>
      <div className="sfc-rl">
        <Rail flags={row.rail} />
        {row.branched && <Rail flags={row.rail} branch="b" lit={row.railB} />}
        <span className="sfc-box" data-initial={row.initial} data-branch={row.branched && row.branch === 1 ? 'b' : undefined} />
      </div>
      <div className="sfc-tc">
        <div className="sfc-name flex justify-between gap-2 text-data">
          <span>{stepLabel(step)}{step.kind === 'draft' ? draftVersion : ''}</span>
          <span className="text-caption tabular-nums text-ink-muted">{dur !== null ? formatMs(dur) : ''}</span>
        </div>
        <div className="sfc-detail mt-0.5 text-caption text-ink-2" data-bad={bad}>
          <StepDetail step={step} state={state} row={row} archived={archived} />
          {detail && <StepInspector step={step} />}
        </div>
      </div>
      <div className="sfc-trace" aria-hidden>
        <TraceBar step={step} axis={axis} />
      </div>
    </li>
  )
}

function TraceBar({ step, axis }: { step: TimelineStep; axis: number }) {
  if (step.startMs === null) return null
  const end = step.endMs ?? axis
  const left = Math.min(100, (step.startMs / axis) * 100)
  const tick = end - step.startMs < 40
  const width = tick ? 0 : Math.min(100 - left, ((end - step.startMs) / axis) * 100)
  return <span className="sfc-bar" style={{ left: `${left}%`, width: tick ? '2px' : `${width}%` }} />
}

const MAX_REF_CHIPS = 6

function RefChips({ refs }: { refs: readonly string[] }) {
  if (refs.length === 0) return null
  const all = compressRefs(refs)
  const shown = all.slice(0, MAX_REF_CHIPS)
  const hidden = all.length - shown.length
  return (
    <>
      <span aria-hidden className="mx-1 text-ink-muted">→</span>
      {shown.map((r) => (
        <span key={r} className="mx-px inline-flex h-5 items-center rounded-chip border border-edge bg-raised px-1.5 font-mono text-[11.5px] leading-none text-ink-2">
          <span className="text-agent">{r.slice(0, 1)}</span>{r.slice(1)}
        </span>
      ))}
      {hidden > 0 && <span className="ml-1 text-ink-muted">+{hidden} more</span>}
    </>
  )
}

function sentence(code: string): string {
  const t = code.replace(/_/g, ' ')
  return t.charAt(0).toUpperCase() + t.slice(1)
}

function Mono({ children }: { children: React.ReactNode }) {
  return <span className="font-mono text-[11.5px]">{children}</span>
}

function StepDetail({
  step, state, row, archived,
}: { step: TimelineStep; state: TimelineState; row: Extract<Row, { kind: 'step' }>; archived?: ArchivedDraft }) {
  const error = step.error ?? (step.state === 'failed' && step.kind === 'tool' ? state.error?.message ?? null : null)

  switch (step.kind) {
    case 'plan':
      return row.iteration.rationale ? <p>{row.iteration.rationale}</p> : null
    case 'tool': {
      const query = asText(step.args?.query)
      const name = asText(step.args?.query_name)
      const params = paramsText(step.args?.params)
      return (
        <>
          {query && <p>“{query}”</p>}
          {name && <p><Mono>{name}</Mono>{params ? ` ${params}` : ''}</p>}
          {error ? <p>{error}</p> : step.summary && <p>{step.summary}<RefChips refs={step.refs} /></p>}
        </>
      )
    }
    case 'draft': {
      const final = row.iteration.n === state.iterations[state.iterations.length - 1].n ? state.final : null
      return (
        <>
          {final && !final.refused && final.first_token_ms !== null && <p>First token at {formatAxis(final.first_token_ms)}</p>}
          {archived && <ArchivedDraftView draft={archived} />}
        </>
      )
    }
    case 'critic': {
      const r = row.iteration.critic
      if (!r) return null
      return (
        <>
          <p>{r.verdict === 'pass' ? `${r.numbers_verified} of ${r.numbers_checked} numbers verified` : `${r.numbers_verified} of ${r.numbers_checked} verified`}</p>
          {step.mismatches.map((m) => (
            <p key={m.value + m.context} className="text-danger">
              <Mono>{m.value}</Mono>{' '}
              <X aria-hidden className="inline size-3 align-[-1px]" />
              <span className="sr-only"> not in the evidence,</span>{' '}
              {m.closest_value !== null && m.closest_ref
                ? <>closest <Mono>{m.closest_ref} {m.closest_value}%</Mono></>
                : 'no close match'}
            </p>
          ))}
          {r.invalid_refs.length > 0 && <p className="text-danger">Unknown references: <Mono>{r.invalid_refs.join(', ')}</Mono></p>}
          {r.missing_citations && <p className="text-danger">Missing citations</p>}
        </>
      )
    }
    case 'respond':
      return step.state === 'pending' ? null : <p>Citations, records and confidence attached</p>
    case 'refuse':
      return <p>{state.final?.refusal_reason ? sentence(state.final.refusal_reason) : 'Not enough evidence to answer'}</p>
  }
}

function ArchivedDraftView({ draft }: { draft: ArchivedDraft }) {
  return (
    <Collapsible>
      <CollapsibleTrigger className="group/draft mt-1 inline-flex items-center gap-1 rounded-control text-caption text-ink-2 outline-none hover:text-ink focus-visible:ring-2 focus-visible:ring-agent">
        <ChevronRight aria-hidden className="size-3 transition-transform duration-[var(--duration-state)] group-data-[state=open]/draft:rotate-90" />
        <span className="group-data-[state=open]/draft:hidden">Show rejected draft</span>
        <span className="hidden group-data-[state=open]/draft:inline">Hide rejected draft</span>
      </CollapsibleTrigger>
      <CollapsibleContent>
        <p className="mt-1 text-ink-muted line-through decoration-danger/70">
          <span className="sr-only">Rejected draft {draft.version}: </span>{draft.text}
        </p>
      </CollapsibleContent>
    </Collapsible>
  )
}
