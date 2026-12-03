import { useEffect, useState } from 'react'
import { CircleAlert, History, RotateCcw } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Button } from '@/components/ui/button'
import { AgentTimeline } from '@/features/timeline/agent-timeline'
import { Answer, PROSE } from './answer'
import type { ChatMessage } from './use-chat-stream'

export function UserMessage({ message }: { message: ChatMessage }) {
  return (
    <div className="flex justify-end">
      <p className="max-w-[85%] whitespace-pre-wrap break-words rounded-panel bg-raised px-3 py-2 text-body text-ink">
        {message.content}
      </p>
    </div>
  )
}

/** Live elapsed seconds while waiting for the model (the backend answers in one burst). */
function Thinking() {
  const [seconds, setSeconds] = useState(0)
  useEffect(() => {
    const t = setInterval(() => setSeconds((s) => s + 1), 1000)
    return () => clearInterval(t)
  }, [])
  return (
    <p className="flex items-center gap-2 text-body text-ink-2" role="status">
      <span className="flex gap-1" aria-hidden="true">
        {[0, 1, 2].map((i) => (
          <span
            key={i}
            className="size-1.5 animate-pulse rounded-full bg-agent"
            style={{ animationDelay: `${i * 160}ms` }}
          />
        ))}
      </span>
      Thinking
      <span className="tabular text-caption text-ink-muted">{seconds} s</span>
    </p>
  )
}

function Caret() {
  return <span aria-hidden="true" className="ml-0.5 inline-block h-[1.05em] w-0.5 translate-y-[0.15em] animate-pulse bg-agent" />
}

export function AssistantMessage({
  message, onRetry, latest = true,
}: { message: ChatMessage; onRetry: () => void; /** Older runs collapse to one line. */ latest?: boolean }) {
  const { status, content, error, replay, latencyMs, final, timeline } = message
  const streaming = status === 'streaming'
  const hasRun = timeline.status !== 'idle'
  return (
    <div className="flex flex-col gap-2" aria-busy={status === 'thinking' || streaming}>
      {hasRun && <AgentTimeline state={timeline} archived={!latest} />}
      {status === 'thinking' && !hasRun && <Thinking />}
      {content !== '' &&
        (status === 'done' ? (
          <Answer content={content} final={final} />
        ) : (
          <p className={`${PROSE} whitespace-pre-wrap`}>
            {content}
            {streaming && <Caret />}
          </p>
        ))}
      {status === 'stopped' && <p className="text-caption text-ink-muted">{content ? 'Stopped' : 'Stopped before an answer'}</p>}
      {status === 'error' && error && (
        <div
          role="alert"
          className="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-control border border-danger/40 bg-danger/10 px-3 py-2"
        >
          <CircleAlert className="size-4 shrink-0 text-danger" strokeWidth={1.5} aria-hidden="true" />
          <p className="min-w-0 flex-1 text-data text-ink">{error.message}</p>
          {error.retryable && (
            <Button variant="outline" size="sm" onClick={onRetry} className="h-8 rounded-control border-control bg-transparent">
              <RotateCcw strokeWidth={1.5} />
              Retry
            </Button>
          )}
        </div>
      )}
      {status === 'done' && (replay || latencyMs !== null || timeline.runId !== null) && (
        <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-caption text-ink-muted">
          {replay && (
            <span className="inline-flex items-center gap-1 rounded-chip border border-info/40 px-1.5 py-0.5 text-info">
              <History className="size-3" strokeWidth={1.5} aria-hidden="true" />
              Replaying recorded run
            </span>
          )}
          {latencyMs !== null && <span className="tabular">{(latencyMs / 1000).toFixed(1)} s</span>}
          {timeline.runId && (
            <Link
              to={`/runs/${timeline.runId}`}
              className="rounded-chip text-info underline underline-offset-2 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-agent"
            >
              View run
            </Link>
          )}
        </p>
      )}
    </div>
  )
}
