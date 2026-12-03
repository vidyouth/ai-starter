import { useEffect, useRef, useState } from 'react'
import { ArrowUp, MessageSquare, Plus, Square, X, Zap } from 'lucide-react'
import { toast } from 'sonner'
import { useDomain, useHealth } from '@/api/hooks'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Switch } from '@/components/ui/switch'
import { Textarea } from '@/components/ui/textarea'
import { AssistantMessage, UserMessage } from '@/features/chat/chat-message'
import { useChatStream } from '@/features/chat/use-chat-stream'
import { Bone, ErrorState } from './states'

/** Copilot column (agent mode): suggested questions, thread, streamed answer, input. */
export function CopilotPanel({ onClose }: { onClose?: () => void }) {
  const domain = useDomain()
  const health = useHealth()
  const [faultInjection, setFaultInjection] = useState(false)
  const chat = useChatStream(undefined, {
    mode: 'agent',
    faultInjection,
    onNotice: (n) => (n.level === 'warning' ? toast.warning(n.message) : toast.info(n.message)),
  })
  const [draft, setDraft] = useState('')
  const scrollRef = useRef<HTMLDivElement>(null)
  const stickRef = useRef(true)

  // Follow the answer while the reader stays at the bottom.
  useEffect(() => {
    const el = scrollRef.current
    if (el && stickRef.current) el.scrollTop = el.scrollHeight
  }, [chat.messages])

  const submit = (text: string) => {
    if (chat.running || !text.trim()) return
    stickRef.current = true
    chat.send(text)
    setDraft('')
  }

  const empty = chat.messages.length === 0
  const vocab = domain.data?.vocabulary
  const topics = vocab ? [vocab.event_plural, vocab.entity_plural].filter(Boolean) : []
  const prompt = topics.length > 0 ? `Ask about ${topics.join(' or ')}.` : 'Ask a question.'
  const placeholder = vocab?.entity_plural ? `Ask about ${vocab.entity_plural}…` : 'Ask a question…'

  return (
    <div className="flex h-full min-h-0 flex-col bg-panel">
      <div className="flex h-16 shrink-0 items-center justify-between gap-3 border-b border-edge px-4">
        <h2 className="text-title text-ink">Copilot</h2>
        <div className="flex min-w-0 items-center gap-2">
          {health.data && (
            <Badge
              variant="outline"
              className="h-5 shrink-0 rounded-chip border-edge px-1.5 font-mono text-[11.5px] text-ink-2"
            >
              {health.data.llm.model}
            </Badge>
          )}
          {!empty && (
            <Button
              variant="ghost"
              size="icon-sm"
              aria-label="New conversation"
              onClick={chat.reset}
              className="text-ink-2"
            >
              <Plus strokeWidth={1.5} />
            </Button>
          )}
          {onClose && (
            <Button variant="ghost" size="icon-sm" aria-label="Close copilot" onClick={onClose} className="text-ink-2">
              <X strokeWidth={1.5} />
            </Button>
          )}
        </div>
      </div>

      <div
        ref={scrollRef}
        onScroll={(e) => {
          const el = e.currentTarget
          stickRef.current = el.scrollHeight - el.scrollTop - el.clientHeight < 48
        }}
        className="min-h-0 flex-1 overflow-y-auto p-4"
        data-testid="copilot-scroll"
      >
        {empty ? (
          <div className="flex flex-col items-start gap-3">
            <p className="flex items-center gap-2 text-body text-ink-2">
              <MessageSquare className="size-4 text-ink-muted" strokeWidth={1.5} aria-hidden="true" />
              {prompt}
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
                onClick={() => submit(q)}
                className="h-auto w-full justify-start whitespace-normal rounded-control border-edge bg-transparent px-3 py-2 text-left text-data font-normal text-ink hover:bg-raised"
              >
                {q}
              </Button>
            ))}
          </div>
        ) : (
          <div className="flex flex-col gap-4" aria-live="polite" data-testid="chat-thread">
            {chat.messages.map((m, i) =>
              m.role === 'user' ? (
                <UserMessage key={m.id} message={m} />
              ) : (
                <AssistantMessage key={m.id} message={m} onRetry={chat.retry} latest={i === chat.messages.length - 1} />
              ),
            )}
          </div>
        )}
      </div>

      <form
        className="shrink-0 border-t border-edge p-4"
        onSubmit={(e) => {
          e.preventDefault()
          submit(draft)
        }}
      >
        <div className="flex items-end gap-2">
          <label htmlFor="copilot-input" className="sr-only">
            Ask the copilot
          </label>
          <Textarea
            id="copilot-input"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault()
                submit(draft)
              }
            }}
            placeholder={placeholder}
            rows={2}
            maxLength={2000}
            className="max-h-32 min-h-0 resize-none rounded-control border-control bg-well text-body"
          />
          {chat.running ? (
            <Button
              type="button"
              variant="outline"
              size="icon-lg"
              aria-label="Stop"
              onClick={chat.stop}
              className="rounded-control border-control"
            >
              <Square className="size-3.5 fill-current" strokeWidth={1.5} />
            </Button>
          ) : (
            <Button
              type="submit"
              size="icon-lg"
              disabled={draft.trim() === ''}
              aria-label="Send"
              className="rounded-control"
            >
              <ArrowUp className="size-4" strokeWidth={2} />
            </Button>
          )}
        </div>
        <div className="mt-1.5 flex items-center justify-between gap-3 text-caption text-ink-muted">
          <p>Enter to send, Shift+Enter for a new line.</p>
          <label htmlFor="fault-injection" className="flex shrink-0 cursor-pointer items-center gap-1.5 text-ink-2">
            <Zap className="size-3.5" strokeWidth={1.5} aria-hidden="true" />
            Inject a fault
            <Switch
              id="fault-injection"
              checked={faultInjection}
              disabled={chat.running}
              onCheckedChange={setFaultInjection}
            />
          </label>
        </div>
      </form>
    </div>
  )
}
