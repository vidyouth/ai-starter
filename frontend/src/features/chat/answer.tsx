import { useMemo, useState, type ComponentProps } from 'react'
import ReactMarkdown, { defaultUrlTransform, type Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { BookOpen, CircleAlert, Database, RotateCcw } from 'lucide-react'
import { useChunk } from '@/api/hooks'
import type { Citation, DataRef, FinalEvent, StatRef } from '@/api/types'
import { Bone } from '@/components/shell/states'
import { Button } from '@/components/ui/button'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { TooltipProvider } from '@/components/ui/tooltip'
import {
  evidenceFrom,
  isValidRef,
  linkifyMarkers,
  MARKER_SCHEME,
  NO_EVIDENCE,
  parseMarkers,
  parseRef,
  readMarkerHref,
} from '@/lib/markers'
import { ConfidenceIndicator, RefusalNote } from './confidence'
import { headingPath, InvalidRef, RefLabel, SourceChip, similarityLabel } from './citation-chip'
import { EvidenceSheet, RecordChip, StatChip, type EvidenceTarget } from './evidence-chip'

export const PROSE =
  'max-w-[68ch] text-body text-ink break-words [&_p+p]:mt-3 [&_ul]:my-2 [&_ul]:list-disc [&_ul]:pl-5 [&_ol]:my-2 [&_ol]:list-decimal [&_ol]:pl-5 [&_li]:mt-1 [&_strong]:font-semibold [&_code]:rounded-chip [&_code]:bg-raised [&_code]:px-1 [&_code]:font-mono [&_code]:text-[12.5px] [&_table]:my-2 [&_table]:text-data [&_th]:border-b [&_th]:border-edge [&_th]:px-2 [&_th]:py-1 [&_th]:text-left [&_td]:border-b [&_td]:border-edge [&_td]:px-2 [&_td]:py-1'

function urlTransform(url: string): string {
  return url.startsWith(MARKER_SCHEME) ? url : defaultUrlTransform(url)
}

/** Full chunk behind a source chip; the excerpt and similarity come from the citation. */
function SourceSheet({ citation, onClose }: { citation: Citation | null; onClose: () => void }) {
  const chunk = useChunk(citation?.chunk_id ?? null)
  const path = citation ? headingPath(chunk.data?.heading_path ?? citation.heading_path) : ''
  const page = chunk.data?.page ?? citation?.page ?? null
  return (
    <Sheet open={citation !== null} onOpenChange={(o) => !o && onClose()}>
      <SheetContent className="w-full gap-0 border-edge bg-panel sm:max-w-md" aria-describedby="source-sheet-desc">
        <SheetHeader className="gap-1 border-b border-edge p-4 pr-14">
          <SheetTitle className="text-title text-ink">{citation?.doc_title ?? 'Source'}</SheetTitle>
          <SheetDescription id="source-sheet-desc" className="text-caption text-ink-2">
            {path}
            {path && page !== null && ' · '}
            {page !== null && <span className="tabular">p. {page}</span>}
          </SheetDescription>
          {citation && (
            <p className="mt-1 flex items-center gap-3 text-caption text-ink-muted">
              <span className="font-mono text-ink">
                <RefLabel text={citation.ref} />
              </span>
              <span>
                Similarity <span className="tabular font-mono text-ink">{similarityLabel(citation.similarity)}</span>
              </span>
            </p>
          )}
        </SheetHeader>
        <div className="min-h-0 flex-1 overflow-y-auto p-4" data-testid="source-sheet-body">
          {chunk.isPending && citation && (
            <div className="grid gap-2" role="status" aria-label="Loading source">
              {[0, 1, 2, 3].map((i) => (
                <Bone key={i} className="h-4" />
              ))}
            </div>
          )}
          {chunk.isError && (
            <div
              role="alert"
              className="flex flex-wrap items-center gap-3 rounded-control border border-danger/40 bg-danger/10 px-3 py-2"
            >
              <CircleAlert className="size-4 shrink-0 text-danger" strokeWidth={1.5} aria-hidden="true" />
              <p className="min-w-0 flex-1 text-data text-ink">Couldn&apos;t load the full passage.</p>
              <Button
                variant="outline"
                size="sm"
                onClick={() => void chunk.refetch()}
                className="h-8 rounded-control border-control bg-transparent"
              >
                <RotateCcw strokeWidth={1.5} />
                Retry
              </Button>
            </div>
          )}
          {chunk.data && (
            <p className="whitespace-pre-wrap break-words text-body text-ink" data-testid="source-chunk">
              {chunk.data.content}
            </p>
          )}
        </div>
      </SheetContent>
    </Sheet>
  )
}

/** Cited chunks below the answer: ref, doc title, heading path, similarity. */
function Sources({
  citations,
  onOpen,
  title = 'Sources',
}: {
  citations: Citation[]
  onOpen: (c: Citation) => void
  title?: string
}) {
  if (citations.length === 0) return null
  return (
    <section aria-label={title} className="max-w-[68ch] border-t border-edge pt-2">
      <h3 className="mb-1 text-caption text-ink-muted">{title}</h3>
      <ul className="grid gap-0.5">
        {citations.map((c) => (
          <li key={c.ref}>
            <button
              type="button"
              onClick={() => onOpen(c)}
              className="grid w-full grid-cols-[2.75rem_minmax(0,1fr)_auto] items-baseline gap-2 rounded-control px-1 py-1.5 text-left hover:bg-raised focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-agent"
            >
              <span className="flex items-center gap-1 font-mono text-[12px] text-ink">
                <BookOpen className="size-3 shrink-0 text-ink-2" strokeWidth={1.5} aria-hidden="true" />
                <RefLabel text={c.ref} />
              </span>
              <span className="min-w-0 text-data text-ink">
                {c.doc_title}
                {c.heading_path.length > 0 && <span className="block text-caption text-ink-2">{headingPath(c.heading_path)}</span>}
              </span>
              <span className="tabular font-mono text-caption text-ink-muted">{similarityLabel(c.similarity)}</span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}

/** Data refs behind the answer: id + label; click opens the record sheet. */
export function Records({ refs, onOpen }: { refs: DataRef[]; onOpen?: (t: EvidenceTarget) => void }) {
  if (refs.length === 0) return null
  return (
    <section aria-label="Records" className="max-w-[68ch] border-t border-edge pt-2">
      <h3 className="mb-1 text-caption text-ink-muted">Records</h3>
      <ul className="grid gap-0.5">
        {refs.map((r) => (
          <li key={r.ref}>
            <button
              type="button"
              onClick={() => onOpen?.({ kind: 'R', record: r })}
              className="grid w-full grid-cols-[minmax(0,auto)_minmax(0,1fr)] items-baseline gap-2 rounded-control px-1 py-1.5 text-left hover:bg-raised focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-agent"
            >
              <span className="flex items-center gap-1 font-mono text-[12px] text-ink">
                <Database className="size-3 shrink-0 text-ink-2" strokeWidth={1.5} aria-hidden="true" />
                {r.record_id}
              </span>
              <span className="min-w-0 text-data text-ink">{r.label}</span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}

/** Final answer: markdown with evidence markers turned into chips, plus Sources and the source Sheet. */
export function Answer({ content, final }: { content: string; final: FinalEvent | null }) {
  const [open, setOpen] = useState<Citation | null>(null)
  const [evidenceOpen, setEvidenceOpen] = useState<EvidenceTarget | null>(null)
  const evidence = useMemo(() => (final ? evidenceFrom(final) : NO_EVIDENCE), [final])
  const markdown = useMemo(() => linkifyMarkers(content, evidence), [content, evidence])
  const bySRef = useMemo(() => new Map((final?.citations ?? []).map((c) => [c.ref, c])), [final])
  const byRRef = useMemo(() => new Map((final?.data_refs ?? []).map((d) => [d.ref, d])), [final])
  const byKRef = useMemo(() => new Map((final?.stats ?? []).map((k): [string, StatRef] => [k.ref, k])), [final])
  const refused = final?.refused === true
  const cited = useMemo(() => {
    // A refusal cites nothing, so the nearest sources it carries are listed instead.
    if (refused) return final?.citations ?? []
    const seen = new Set<string>()
    for (const s of parseMarkers(content, evidence)) {
      if (s.type === 'marker' && s.kind === 'S' && s.valid) seen.add(s.ref)
    }
    return (final?.citations ?? []).filter((c) => seen.has(c.ref))
  }, [content, evidence, final, refused])

  // Stable identity: a new component type per render would remount every chip.
  const components = useMemo<Components>(() => {
    const Link = ({ href, children }: ComponentProps<'a'>) => {
      const m = readMarkerHref(href)
      if (!m) {
        return (
          <a href={href} target="_blank" rel="noreferrer noopener" className="text-info underline underline-offset-2">
            {children}
          </a>
        )
      }
      // Validity is re-checked against the final evidence: the href is model-writable text.
      const marker = parseRef(m.ref)
      if (isValidRef(marker, evidence)) {
        if (marker.kind === 'S') {
          const citation = bySRef.get(m.ref)
          if (citation) return <SourceChip citation={citation} onOpen={setOpen} />
        } else if (marker.kind === 'R') {
          const record = byRRef.get(m.ref)
          if (record) return <RecordChip record={record} onOpen={setEvidenceOpen} />
        } else {
          const stat = byKRef.get(m.ref)
          if (stat) return <StatChip stat={stat} onOpen={setEvidenceOpen} />
        }
      }
      return <InvalidRef text={marker.label} />
    }
    return { a: Link }
  }, [bySRef, byRRef, byKRef, evidence])

  return (
    <TooltipProvider delayDuration={150}>
      <div className="flex flex-col gap-3">
        <div className={PROSE}>
          <ReactMarkdown
            remarkPlugins={[remarkGfm]}
            urlTransform={urlTransform}
            components={components}
            disallowedElements={['img']}
          >
            {markdown}
          </ReactMarkdown>
        </div>
        {final && refused && <RefusalNote />}
        {final && !refused && final.confidence && <ConfidenceIndicator confidence={final.confidence} critic={final.critic} />}
        <Sources citations={cited} onOpen={setOpen} title={refused ? 'Nearest sources' : 'Sources'} />
        {final && !refused && <Records refs={final.data_refs} onOpen={setEvidenceOpen} />}
      </div>
      <SourceSheet citation={open} onClose={() => setOpen(null)} />
      <EvidenceSheet target={evidenceOpen} onClose={() => setEvidenceOpen(null)} />
    </TooltipProvider>
  )
}
