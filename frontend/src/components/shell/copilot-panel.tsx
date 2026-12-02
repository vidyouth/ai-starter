import { useState } from 'react'
import { ArrowUp, MessageSquare, X } from 'lucide-react'
import { useDomain, useHealth } from '@/api/hooks'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'
import { Bone, ErrorState } from './states'

/**
 * TODO(stub): copilot column. Header, suggested questions (from /api/domain) and the input
 * frame are real; sending and the agent timeline arrive with the chat task.
 */
export function CopilotPanel({ onClose }: { onClose?: () => void }) {
  const domain = useDomain()
  const health = useHealth()
  const [draft, setDraft] = useState('')

  return (
    <div className="flex h-full min-h-0 flex-col bg-panel">
      <div className="flex h-16 shrink-0 items-center justify-between gap-3 border-b border-edge px-4">
        <h2 className="text-title text-ink">Copilot</h2>
        <div className="flex min-w-0 items-center gap-2">
        {health.data && (
          <Badge
            variant="outline"
            className="h-5 max-w-[60%] truncate rounded-chip border-edge px-1.5 font-mono text-[11.5px] text-ink-2"
          >
            {health.data.llm.model}
          </Badge>
        )}
        {onClose && (
          <Button variant="ghost" size="icon-sm" aria-label="Close copilot" onClick={onClose} className="text-ink-2">
            <X strokeWidth={1.5} />
          </Button>
        )}
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto p-4" data-testid="copilot-scroll">
        <div className="flex flex-col items-start gap-3">
          <p className="flex items-center gap-2 text-body text-ink-2">
            <MessageSquare className="size-4 text-ink-muted" strokeWidth={1.5} aria-hidden="true" />
            Ask about incidents, machines or manuals.
          </p>
          {domain.isPending && (
            <div className="grid w-full gap-2">
              {[0, 1, 2].map((i) => (
                <Bone key={i} className="h-9 w-full rounded-control" />
              ))}
            </div>
          )}
          {domain.isError && (
            <div className="w-full rounded-control border border-edge">
              <ErrorState message="Couldn't load suggested questions." onRetry={() => void domain.refetch()} />
            </div>
          )}
          {domain.data?.suggested_questions.map((q) => (
            <Button
              key={q}
              variant="outline"
              onClick={() => setDraft(q)}
              className="h-auto w-full justify-start whitespace-normal rounded-control border-edge bg-transparent px-3 py-2 text-left text-data font-normal text-ink hover:bg-raised"
            >
              {q}
            </Button>
          ))}
        </div>
      </div>

      <form className="shrink-0 border-t border-edge p-4" onSubmit={(e) => e.preventDefault()}>
        <div className="flex items-end gap-2">
          <label htmlFor="copilot-input" className="sr-only">
            Ask the copilot
          </label>
          <Textarea
            id="copilot-input"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder="Ask about the line…"
            rows={2}
            className="min-h-0 resize-none rounded-control border-control bg-well text-body"
          />
          <Button type="submit" size="icon-lg" disabled aria-label="Send question" className="rounded-control">
            <ArrowUp className="size-4" strokeWidth={2} />
          </Button>
        </div>
        <p className="mt-1.5 text-caption text-ink-muted">Sending is not connected yet.</p>
      </form>
    </div>
  )
}
