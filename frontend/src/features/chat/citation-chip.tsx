import { BookOpen, Database, Sigma } from 'lucide-react'
import type { Citation } from '@/api/types'
import { HoverCard, HoverCardContent, HoverCardTrigger } from '@/components/ui/hover-card'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { cn } from '@/lib/utils'
import { parseRef } from '@/lib/markers'

const CHIP =
  'mx-0.5 inline-flex h-5 items-center gap-1 rounded-chip bg-raised px-1.5 align-baseline font-mono text-[12px] leading-none text-ink'

/** Ref letter in the accent, the rest in ink: "S" + "2". */
export function RefLabel({ text }: { text: string }) {
  return (
    <span>
      <span className="text-agent">{text.slice(0, 1)}</span>
      {text.slice(1)}
    </span>
  )
}

export function headingPath(path: string[]): string {
  return path.join(' › ')
}

export function similarityLabel(v: number): string {
  return v.toFixed(2)
}

/** S chip: hover or focus shows the excerpt, click opens the source sheet. */
export function SourceChip({ citation, onOpen }: { citation: Citation; onOpen: (c: Citation) => void }) {
  const path = headingPath(citation.heading_path)
  return (
    <HoverCard openDelay={150} closeDelay={80}>
      <HoverCardTrigger asChild>
        <button
          type="button"
          onClick={() => onOpen(citation)}
          aria-label={`Source ${citation.ref}, ${citation.doc_title}`}
          className={cn(
            CHIP,
            'cursor-pointer hover:bg-edge focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-agent',
          )}
        >
          <BookOpen className="size-3 text-ink-2" strokeWidth={1.5} aria-hidden="true" />
          <RefLabel text={citation.ref} />
        </button>
      </HoverCardTrigger>
      <HoverCardContent
        align="start"
        className="flex w-80 max-w-[calc(100vw-2rem)] flex-col gap-2 rounded-panel border border-edge bg-raised p-3 text-ink ring-0"
      >
        <p className="text-data font-semibold text-ink">{citation.doc_title}</p>
        {(path || citation.page !== null) && (
          <p className="text-caption text-ink-2">
            {path}
            {path && citation.page !== null && <span className="text-ink-muted">{' · '}</span>}
            {citation.page !== null && <span className="tabular">p. {citation.page}</span>}
          </p>
        )}
        <p className="line-clamp-6 text-data text-ink-2">{citation.excerpt}</p>
        <p className="text-caption text-ink-muted">
          Similarity <span className="tabular font-mono text-ink">{similarityLabel(citation.similarity)}</span>
        </p>
      </HoverCardContent>
    </HoverCard>
  )
}

/** Unknown or invalid ref: plain text with a danger underline (DESIGN 4.6). */
export function InvalidRef({ text }: { text: string }) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span
          tabIndex={0}
          className="mx-0.5 cursor-help font-mono text-[12px] text-ink-2 underline decoration-danger decoration-2 underline-offset-2 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-agent"
        >
          {text}
        </span>
      </TooltipTrigger>
      <TooltipContent>Ref not found in evidence</TooltipContent>
    </Tooltip>
  )
}

/**
 * TODO(stub): R and K chips are non-interactive until T52 adds record and stat
 * hover cards and drawers.
 */
export function StubChip({ refText }: { refText: string }) {
  const m = parseRef(refText)
  const Icon = m.kind === 'R' ? Database : Sigma
  return (
    <span className={CHIP} data-testid="stub-chip" title={m.kind === 'R' ? 'Record' : 'Computed value'}>
      <Icon className="size-3 text-ink-2" strokeWidth={1.5} aria-hidden="true" />
      {m.kind === 'R' ? <span>{m.label}</span> : <RefLabel text={m.label} />}
    </span>
  )
}
