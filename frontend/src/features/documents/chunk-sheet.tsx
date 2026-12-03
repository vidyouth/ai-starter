import { CircleAlert, FileText, RotateCcw } from 'lucide-react'
import { useDocChunks } from '@/api/hooks'
import type { DocumentOut } from '@/api/types'
import { Bone, EmptyState } from '@/components/shell/states'
import { Button } from '@/components/ui/button'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { headingPath } from '@/features/chat/citation-chip'
import { failureDetail } from './logic'

/** Row click opens this: heading path, page and content per chunk (DESIGN 3.3). */
export function ChunkSheet({ doc, onClose }: { doc: DocumentOut | null; onClose: () => void }) {
  const ready = doc?.status === 'ready'
  const chunks = useDocChunks(ready ? doc.id : null)
  const items = chunks.data?.pages.flatMap((p) => p.items) ?? []
  const total = chunks.data?.pages[0]?.total ?? 0

  return (
    <Sheet open={doc !== null} onOpenChange={(o) => !o && onClose()}>
      <SheetContent className="w-full gap-0 border-edge bg-panel sm:max-w-lg" aria-describedby="chunk-sheet-desc">
        <SheetHeader className="gap-1 border-b border-edge p-4 pr-14">
          <SheetTitle className="text-title text-ink">{doc?.title ?? 'Document'}</SheetTitle>
          <SheetDescription id="chunk-sheet-desc" className="text-caption text-ink-2">
            {doc?.filename}
            {ready && <span className="tabular">{` · ${total || doc.chunk_count} chunks`}</span>}
          </SheetDescription>
        </SheetHeader>
        <div className="min-h-0 flex-1 overflow-y-auto p-4" data-testid="chunk-sheet-body">
          {doc?.status === 'failed' && (
            <div role="alert" className="flex items-start gap-3 rounded-control border border-danger/40 bg-danger/10 px-3 py-2">
              <CircleAlert className="mt-0.5 size-4 shrink-0 text-danger" strokeWidth={1.5} aria-hidden="true" />
              <p className="text-data text-ink">{failureDetail(doc.filename, doc.error)}</p>
            </div>
          )}
          {doc?.status === 'processing' && (
            <EmptyState icon={FileText} className="py-12">
              Still processing. Chunks appear here once the document is ready.
            </EmptyState>
          )}
          {ready && chunks.isPending && (
            <div className="grid gap-3" role="status" aria-label="Loading chunks">
              {[0, 1, 2].map((i) => (
                <Bone key={i} className="h-20" />
              ))}
            </div>
          )}
          {ready && chunks.isError && (
            <div role="alert" className="flex flex-wrap items-center gap-3 rounded-control border border-danger/40 bg-danger/10 px-3 py-2">
              <CircleAlert className="size-4 shrink-0 text-danger" strokeWidth={1.5} aria-hidden="true" />
              <p className="min-w-0 flex-1 text-data text-ink">Couldn&apos;t load the chunks.</p>
              <Button
                variant="outline"
                size="sm"
                onClick={() => void chunks.refetch()}
                className="h-8 rounded-control border-control bg-transparent"
              >
                <RotateCcw strokeWidth={1.5} />
                Retry
              </Button>
            </div>
          )}
          {ready && chunks.data && items.length === 0 && (
            <EmptyState icon={FileText} className="py-12">
              This document has no chunks.
            </EmptyState>
          )}
          {items.length > 0 && (
            <ol className="grid gap-3">
              {items.map((c) => {
                const path = headingPath(c.heading_path)
                return (
                  <li key={c.id} className="rounded-control border border-edge bg-raised p-3" data-testid="chunk-item">
                    <p className="mb-1.5 flex items-baseline gap-2 text-caption text-ink-2">
                      <span className="tabular font-mono text-ink">#{c.chunk_idx + 1}</span>
                      {path && <span className="min-w-0 truncate">{path}</span>}
                      {c.page !== null && <span className="tabular ml-auto shrink-0 text-ink-muted">p. {c.page}</span>}
                    </p>
                    <p className="whitespace-pre-wrap break-words text-data text-ink">{c.content}</p>
                  </li>
                )
              })}
            </ol>
          )}
          {chunks.hasNextPage && (
            <Button
              variant="outline"
              size="sm"
              disabled={chunks.isFetchingNextPage}
              onClick={() => void chunks.fetchNextPage()}
              className="mt-3 h-8 w-full rounded-control border-control bg-transparent"
            >
              {chunks.isFetchingNextPage ? 'Loading…' : `Show more (${items.length} of ${total})`}
            </Button>
          )}
        </div>
      </SheetContent>
    </Sheet>
  )
}
