import { CircleX, Ellipsis, Loader } from 'lucide-react'
import type { DocumentOut } from '@/api/types'
import { Bone } from '@/components/shell/states'
import { Button } from '@/components/ui/button'
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from '@/components/ui/dropdown-menu'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { cn } from '@/lib/utils'
import { failureReason, formatAdded } from './logic'

/** Status uses shape + word (DESIGN 3.3): Ready is plain, Processing spins in `info`, Failed is `danger`. */
export function StatusBadge({ doc }: { doc: DocumentOut }) {
  if (doc.status === 'processing') {
    return (
      <span className="inline-flex items-center gap-1.5 text-data text-info">
        <Loader className="size-3.5 animate-spin motion-reduce:animate-none" strokeWidth={1.5} aria-hidden="true" />
        Processing
      </span>
    )
  }
  if (doc.status === 'failed') {
    return (
      <span className="inline-flex items-center gap-1.5 text-data text-danger">
        <CircleX className="size-3.5" strokeWidth={1.5} aria-hidden="true" />
        {failureReason(doc.error)}
      </span>
    )
  }
  return <span className="text-data text-ink">Ready</span>
}

const HEAD = 'h-9 px-3 text-caption font-normal text-ink-2'
const HIDE_SM = 'max-md:hidden'

export function DocumentsTable({
  items,
  onOpen,
  onDelete,
}: {
  items: DocumentOut[]
  onOpen: (d: DocumentOut) => void
  onDelete: (d: DocumentOut) => void
}) {
  return (
    <Table className="text-data">
      <TableHeader className="[&_tr]:border-edge">
        <TableRow className="border-edge hover:bg-transparent">
          <TableHead className={cn(HEAD, 'sticky top-0')}>Title</TableHead>
          <TableHead className={cn(HEAD, HIDE_SM)}>Source</TableHead>
          <TableHead className={cn(HEAD, HIDE_SM, 'text-right')}>Pages</TableHead>
          <TableHead className={cn(HEAD, 'text-right')}>Chunks</TableHead>
          <TableHead className={HEAD}>Status</TableHead>
          <TableHead className={cn(HEAD, HIDE_SM)}>Added</TableHead>
          <TableHead className={cn(HEAD, 'w-10')}>
            <span className="sr-only">Actions</span>
          </TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {items.map((d) => (
          <TableRow
            key={d.id}
            onClick={() => onOpen(d)}
            className="min-h-9 cursor-pointer border-edge hover:bg-raised"
            data-testid="doc-row"
          >
            <TableCell className="px-3 py-1">
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation()
                  onOpen(d)
                }}
                className="block max-w-[9.5rem] rounded-chip text-left md:max-w-none text-data text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-agent"
              >
                {d.title}
              </button>
            </TableCell>
            <TableCell className={cn('px-3 py-0 text-ink-2', HIDE_SM)}>{d.source === 'seed' ? 'Seed' : 'Upload'}</TableCell>
            <TableCell className={cn('tabular px-3 py-0 text-right font-mono text-mono text-ink-2', HIDE_SM)}>
              {d.page_count ?? '-'}
            </TableCell>
            <TableCell className="tabular px-3 py-0 text-right font-mono text-mono text-ink-2">
              {d.status === 'ready' ? d.chunk_count : '-'}
            </TableCell>
            <TableCell className="px-3 py-0 whitespace-nowrap">
              <StatusBadge doc={d} />
            </TableCell>
            <TableCell className={cn('px-3 py-0 whitespace-nowrap text-ink-2', HIDE_SM)}>
              {formatAdded(d.created_at)}
            </TableCell>
            <TableCell className="px-1 py-0 text-right" onClick={(e) => e.stopPropagation()}>
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon-sm"
                    aria-label={`Actions for ${d.title}`}
                    className="text-ink-2"
                  >
                    <Ellipsis strokeWidth={1.5} />
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end" className="rounded-control border border-edge bg-raised">
                  <DropdownMenuItem onSelect={() => onOpen(d)}>View chunks</DropdownMenuItem>
                  <DropdownMenuItem variant="destructive" onSelect={() => onDelete(d)}>
                    Delete
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}

export function DocumentsSkeleton() {
  return (
    <div className="grid" role="status" aria-label="Loading documents">
      {[0, 1, 2, 3].map((i) => (
        <div key={i} className="flex h-9 items-center gap-4 border-b border-edge px-3 last:border-b-0">
          <Bone className="h-3.5 w-48 max-sm:flex-1" />
          <Bone className="h-3.5 w-12 max-md:hidden" />
          <Bone className="ml-auto h-3.5 w-16" />
        </div>
      ))}
    </div>
  )
}
