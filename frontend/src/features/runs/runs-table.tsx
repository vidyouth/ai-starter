import { Check, Loader, X } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import type { RunSummary } from '@/api/types'
import { Bone } from '@/components/shell/states'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { cn } from '@/lib/utils'
import { formatLatency, formatWhen, runStatus } from './logic'

const HEAD = 'h-9 px-3 text-caption font-normal text-ink-2'
const HIDE_SM = 'max-md:hidden'
const BAND_TONE = { high: 'text-agent', medium: 'text-warn', low: 'text-danger' } as const

function Band({ band }: { band: RunSummary['confidence_band'] }) {
  if (!band) return <span className="text-ink-muted">-</span>
  return <span className={BAND_TONE[band]}>{band.charAt(0).toUpperCase() + band.slice(1)}</span>
}

function Verdict({ verdict }: { verdict: RunSummary['critic_verdict'] }) {
  if (verdict === 'pass') {
    return <span className="inline-flex items-center gap-1 text-ink"><Check className="size-3.5 text-agent" strokeWidth={1.5} aria-hidden="true" />Passed</span>
  }
  if (verdict === 'fail') {
    return <span className="inline-flex items-center gap-1 text-danger"><X className="size-3.5" strokeWidth={1.5} aria-hidden="true" />Failed</span>
  }
  return <span className="text-ink-muted">-</span>
}

function Status({ run }: { run: RunSummary }) {
  const { label, tone } = runStatus(run)
  return (
    <span className={cn('inline-flex items-center gap-1 align-bottom', tone === 'bad' && 'text-danger', tone === 'live' && 'text-info')}>
      {tone === 'live' && <Loader className="size-3.5 animate-spin motion-reduce:animate-none" strokeWidth={1.5} aria-hidden="true" />}
      {label}
    </span>
  )
}

export function RunsTable({ items }: { items: RunSummary[] }) {
  const navigate = useNavigate()
  return (
    <Table className="text-data">
      <TableHeader className="[&_tr]:border-edge">
        <TableRow className="border-edge hover:bg-transparent">
          <TableHead className={cn(HEAD, 'sticky top-0')}>Question</TableHead>
          <TableHead className={HEAD}>Confidence</TableHead>
          <TableHead className={cn(HEAD, HIDE_SM)}>Number check</TableHead>
          <TableHead className={cn(HEAD, HIDE_SM, 'text-right')}>Iterations</TableHead>
          <TableHead className={cn(HEAD, 'text-right')}>Latency</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {items.map((r) => (
          <TableRow
            key={r.id}
            onClick={() => navigate(`/runs/${r.id}`)}
            className="min-h-9 cursor-pointer border-edge hover:bg-raised"
            data-testid="run-row"
          >
            <TableCell className="px-3 py-1.5 whitespace-normal">
              <Link
                to={`/runs/${r.id}`}
                onClick={(e) => e.stopPropagation()}
                className="block max-w-[16rem] rounded-chip text-data text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-agent md:max-w-[21rem]"
              >
                {r.question}
              </Link>
              <span className="tabular mt-0.5 block text-caption text-ink-muted">
                <Status run={r} />
                , {formatWhen(r.created_at)}
              </span>
            </TableCell>
            <TableCell className="px-3 py-0 whitespace-nowrap"><Band band={r.confidence_band} /></TableCell>
            <TableCell className={cn('px-3 py-0 whitespace-nowrap', HIDE_SM)}><Verdict verdict={r.critic_verdict} /></TableCell>
            <TableCell className={cn('tabular px-3 py-0 text-right font-mono text-mono text-ink-2', HIDE_SM)}>{r.iterations}</TableCell>
            <TableCell className="tabular px-3 py-0 text-right font-mono text-mono text-ink-2">{formatLatency(r.latency_ms)}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}

export function RunsSkeleton() {
  return (
    <div className="grid" role="status" aria-label="Loading runs">
      {[0, 1, 2, 3, 4].map((i) => (
        <div key={i} className="flex h-9 items-center gap-4 border-b border-edge px-3 last:border-b-0">
          <Bone className="h-3.5 w-64 max-sm:flex-1" />
          <Bone className="h-3.5 w-16 max-md:hidden" />
          <Bone className="ml-auto h-3.5 w-12" />
        </div>
      ))}
    </div>
  )
}
