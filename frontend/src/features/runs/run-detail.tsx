import { useMemo } from 'react'
import { ArrowLeft, SearchX } from 'lucide-react'
import { Link } from 'react-router-dom'
import type { RunDetail } from '@/api/types'
import { Bone, EmptyState, Panel } from '@/components/shell/states'
import { Button } from '@/components/ui/button'
import { Answer } from '@/features/chat/answer'
import { AgentTimeline } from '@/features/timeline/agent-timeline'
import { formatLatency, formatWhen, replayRun, runAnswer, runStatus } from './logic'

export function BackToHistory() {
  return (
    <Link
      to="/runs"
      className="inline-flex w-fit items-center gap-1.5 rounded-control text-data text-ink-2 hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-agent"
    >
      <ArrowLeft className="size-3.5" strokeWidth={1.5} aria-hidden="true" />
      Run history
    </Link>
  )
}

export function RunNotFound() {
  return (
    <Panel aria-label="Run not found">
      <EmptyState
        icon={SearchX}
        className="py-16"
        action={
          <Button asChild variant="outline" size="sm" className="rounded-control border-control">
            <Link to="/runs">Back to run history</Link>
          </Button>
        }
      >
        This run doesn&apos;t exist or was deleted.
      </EmptyState>
    </Panel>
  )
}

export function RunDetailSkeleton() {
  return (
    <div className="grid gap-4" role="status" aria-label="Loading run">
      <Panel className="grid gap-2 p-4">
        <Bone className="h-5 w-2/3" />
        <Bone className="h-3.5 w-48" />
      </Panel>
      <Panel className="grid gap-3 p-4">
        {[0, 1, 2, 3].map((i) => <Bone key={i} className={i % 2 ? "h-4 w-2/3" : "h-4 w-5/6"} />)}
      </Panel>
    </div>
  )
}

function Meta({ run }: { run: RunDetail }) {
  const { label } = runStatus(run)
  const iterations = `${run.iterations} ${run.iterations === 1 ? 'iteration' : 'iterations'}`
  return (
    <dl className="mt-1 flex flex-wrap gap-x-4 gap-y-0.5 text-caption text-ink-muted">
      <div className="flex gap-1"><dt className="sr-only">Status</dt><dd>{label}</dd></div>
      <div className="flex gap-1"><dt className="sr-only">Asked</dt><dd className="tabular">{formatWhen(run.created_at)}</dd></div>
      <div className="flex gap-1"><dt className="sr-only">Mode</dt><dd>{run.mode} mode</dd></div>
      <div className="flex gap-1"><dt className="sr-only">Iterations</dt><dd className="tabular">{iterations}</dd></div>
      <div className="flex gap-1"><dt className="sr-only">Latency</dt><dd className="tabular">{formatLatency(run.latency_ms)}</dd></div>
    </dl>
  )
}

/** Full-width replay of one stored run: question, SFC timeline with inspectable steps, final answer. */
export function RunDetailView({ run }: { run: RunDetail }) {
  const timeline = useMemo(() => replayRun(run), [run])
  const answer = runAnswer(run)
  const hasTrace = timeline.status !== 'idle'
  return (
    <div className="grid min-w-0 gap-4">
      <Panel aria-label="Question" className="p-4">
        <h2 className="max-w-[80ch] break-words text-title text-ink">{run.question}</h2>
        <Meta run={run} />
      </Panel>

      {hasTrace ? (
        <AgentTimeline state={timeline} detail />
      ) : (
        <Panel className="px-4 py-3 text-caption text-ink-muted">No agent trace was stored for this run.</Panel>
      )}

      <Panel aria-label="Answer" className="p-4">
        {answer ? (
          <Answer content={answer} final={run.final} />
        ) : (
          <p className="text-body text-ink-2">
            {run.status === 'running' ? 'This run is still in progress.' : 'This run finished without an answer.'}
          </p>
        )}
      </Panel>
    </div>
  )
}
