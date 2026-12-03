import { useEffect, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import { CircleAlert, History, RotateCcw } from 'lucide-react'
import { Button } from '@/components/ui/button'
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

const PROSE =
  'max-w-[68ch] text-body text-ink break-words [&_p+p]:mt-3 [&_ul]:my-2 [&_ul]:list-disc [&_ul]:pl-5 [&_ol]:my-2 [&_ol]:list-decimal [&_ol]:pl-5 [&_li]:mt-1 [&_strong]:font-semibold [&_code]:rounded-chip [&_code]:bg-raised [&_code]:px-1 [&_code]:font-mono [&_code]:text-[12.5px]'

export function AssistantMessage({ message, onRetry }: { message: ChatMessage; onRetry: () => void }) {
  const { status, content, error, replay, latencyMs } = message
  const streaming = status === 'streaming'
  return (
    <div className="flex flex-col gap-2" aria-busy={status === 'thinking' || streaming}>
      {status === 'thinking' && <Thinking />}
      {content !== '' &&
        (status === 'done' ? (
          <div className={PROSE}>
            <ReactMarkdown>{content}</ReactMarkdown>
          </div>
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
      {status === 'done' && (replay || latencyMs !== null) && (
        <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-caption text-ink-muted">
          {replay && (
            <span className="inline-flex items-center gap-1 rounded-chip border border-info/40 px-1.5 py-0.5 text-info">
              <History className="size-3" strokeWidth={1.5} aria-hidden="true" />
              Replaying recorded run
            </span>
          )}
          {latencyMs !== null && <span className="tabular">{(latencyMs / 1000).toFixed(1)} s</span>}
        </p>
      )}
    </div>
  )
}
