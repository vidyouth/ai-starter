import { useRef, useState } from 'react'
import { CircleAlert, Database, RotateCcw, Sigma } from 'lucide-react'
import { ApiException } from '@/api/client'
import { useRecord } from '@/api/hooks'
import type { DataRef, JsonScalar, StatRef } from '@/api/types'
import { Bone } from '@/components/shell/states'
import { Button } from '@/components/ui/button'
import { HoverCard, HoverCardContent, HoverCardTrigger } from '@/components/ui/hover-card'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { cn } from '@/lib/utils'
import { CHIP, RefLabel } from './citation-chip'

const FOCUS = 'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-agent'
const CARD = 'flex w-80 max-w-[calc(100vw-2rem)] flex-col gap-2 rounded-panel border border-edge bg-raised p-3 text-ink ring-0'
const PREVIEW_FIELDS = 6
const PREVIEW_GROUPS = 5

/** What a chip opens in the evidence sheet. */
export type EvidenceTarget = { kind: 'R'; record: DataRef } | { kind: 'K'; stat: StatRef }

/**
 * Hover-card state for a chip that also opens a sheet. A click closes the card and keeps it
 * closed until the next hover or key press, so a pending hover delay can't reopen it above the sheet.
 */
function useChipCard(onClick: () => void) {
  const [open, setOpen] = useState(false)
  const clicked = useRef(false)
  return {
    card: {
      open,
      onOpenChange: (o: boolean) => setOpen(o && !clicked.current),
    },
    trigger: {
      onClick: () => {
        clicked.current = true
        setOpen(false)
        onClick()
      },
      // The sheet's overlay fires pointerleave on the chip, so only a fresh hover or key press re-arms the card.
      onPointerEnter: () => {
        clicked.current = false
      },
      onKeyDown: () => {
        clicked.current = false
      },
    },
    open,
  }
}

const NUMBER = new Intl.NumberFormat('en-US', { maximumFractionDigits: 2 })

export function formatScalar(v: JsonScalar): string {
  if (v === null || v === '') return '—'
  if (typeof v === 'number') return NUMBER.format(v)
  if (typeof v === 'boolean') return v ? 'yes' : 'no'
  return v
}

export function fieldLabel(key: string): string {
  const spaced = key.replace(/_/g, ' ')
  return spaced.charAt(0).toUpperCase() + spaced.slice(1)
}

const OP_LABEL: Record<StatRef['op'], string> = {
  count: 'Count',
  sum: 'Sum',
  mean: 'Mean',
  median: 'Median',
  min: 'Minimum',
  max: 'Maximum',
  p90: '90th percentile',
  share: 'Share',
  rate_per_day: 'Rate per day',
  trend: 'Trend per day',
  delta_pct: 'Change',
}

export function statValue(stat: Pick<StatRef, 'op' | 'unit'>, value: number | null): string {
  if (value === null) return '—'
  const unit = stat.unit ?? (stat.op === 'share' || stat.op === 'delta_pct' ? '%' : '')
  const n = NUMBER.format(value)
  return unit === '%' ? `${n}%` : unit ? `${n} ${unit}` : n
}

function Fields({ fields, limit }: { fields: Record<string, JsonScalar>; limit?: number }) {
  const all = Object.entries(fields)
  const shown = limit ? all.slice(0, limit) : all
  if (all.length === 0) return <p className="text-data text-ink-muted">No fields.</p>
  return (
    <>
      <dl className="grid grid-cols-[minmax(0,6.5rem)_minmax(0,1fr)] gap-x-3 gap-y-1 text-data">
        {shown.map(([k, v]) => (
          <div key={k} className="contents">
            <dt className="text-ink-muted">{fieldLabel(k)}</dt>
            <dd className="tabular min-w-0 break-words text-ink">{formatScalar(v)}</dd>
          </div>
        ))}
      </dl>
      {limit !== undefined && all.length > limit && (
        <p className="text-caption text-ink-muted">+{all.length - limit} more in the record</p>
      )}
    </>
  )
}

function RecordError({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  const missing = error instanceof ApiException && error.status === 404
  return (
    <div role="alert" className="flex flex-wrap items-center gap-2 rounded-control border border-danger/40 bg-danger/10 px-2 py-1.5">
      <CircleAlert className="size-4 shrink-0 text-danger" strokeWidth={1.5} aria-hidden="true" />
      <p className="min-w-0 flex-1 text-data text-ink">{missing ? 'Record not found.' : "Couldn't load the record."}</p>
      {!missing && (
        <Button variant="outline" size="sm" onClick={onRetry} className="h-8 rounded-control border-control bg-transparent">
          <RotateCcw strokeWidth={1.5} />
          Retry
        </Button>
      )}
    </div>
  )
}

/** Record fields from /api/refs/{id}: skeleton, error and data states. `limit` trims the hover preview. */
function RecordBody({ record, enabled, limit }: { record: DataRef; enabled: boolean; limit?: number }) {
  const q = useRecord(record.ref, enabled)
  if (q.isError) return <RecordError error={q.error} onRetry={() => void q.refetch()} />
  if (!q.data) {
    return (
      <div className="grid gap-2" role="status" aria-label="Loading record">
        {[0, 1, 2, 3].map((i) => (
          <Bone key={i} className="h-4" />
        ))}
      </div>
    )
  }
  return <Fields fields={q.data.fields} limit={limit} />
}

/** R chip: hover or focus fetches the record and shows its fields, click opens the sheet. */
export function RecordChip({ record, onOpen }: { record: DataRef; onOpen: (t: EvidenceTarget) => void }) {
  const chip = useChipCard(() => onOpen({ kind: 'R', record }))
  return (
    <HoverCard openDelay={150} closeDelay={80} {...chip.card}>
      <HoverCardTrigger asChild>
        <button
          type="button"
          {...chip.trigger}
          aria-label={`Record ${record.record_id}, ${record.label}`}
          className={cn(CHIP, 'cursor-pointer hover:bg-edge', FOCUS)}
        >
          <Database className="size-3 text-ink-2" strokeWidth={1.5} aria-hidden="true" />
          <span>{record.record_id}</span>
        </button>
      </HoverCardTrigger>
      <HoverCardContent align="start" collisionPadding={8} className={CARD}>
        <div>
          <p className="text-data font-semibold text-ink">{record.label}</p>
          {record.entity && <p className="text-caption text-ink-2">{fieldLabel(record.entity)}</p>}
        </div>
        <RecordBody record={record} enabled={chip.open} limit={PREVIEW_FIELDS} />
      </HoverCardContent>
    </HoverCard>
  )
}

/** Computed value: op and column, the number, n, and per-group values. */
export function StatCard({ stat, limit }: { stat: StatRef; limit?: number }) {
  const groups = stat.groups ?? []
  const shown = limit ? groups.slice(0, limit) : groups
  return (
    <div className="flex flex-col gap-2" data-testid="stat-card">
      <div>
        <p className="text-caption text-ink-2">
          {OP_LABEL[stat.op]}
          {stat.column && <span className="font-mono text-ink"> {stat.column}</span>}
        </p>
        {stat.value !== null && (
          <p className="tabular text-title text-ink" data-testid="stat-value">
            {statValue(stat, stat.value)}
          </p>
        )}
        <p className="text-caption text-ink-muted">
          Computed from <span className="tabular font-mono text-ink">{NUMBER.format(stat.n)}</span> rows
        </p>
      </div>
      {stat.description && <p className="text-data text-ink-2">{stat.description}</p>}
      {groups.length > 0 && (
        <table className="w-full text-data" aria-label={stat.group_by ? `By ${stat.group_by}` : 'Groups'}>
          <thead>
            <tr className="text-caption text-ink-muted">
              <th scope="col" className="pb-1 text-left font-normal">
                {stat.group_by ? fieldLabel(stat.group_by) : 'Group'}
              </th>
              <th scope="col" className="pb-1 text-right font-normal">
                Value
              </th>
              <th scope="col" className="pb-1 pl-3 text-right font-normal">
                n
              </th>
            </tr>
          </thead>
          <tbody>
            {shown.map((g) => (
              <tr key={g.key} className="border-t border-edge">
                <td className="min-w-0 break-words py-1 text-ink">{g.key}</td>
                <td className="tabular py-1 text-right font-mono text-ink">{statValue(stat, g.value)}</td>
                <td className="tabular py-1 pl-3 text-right font-mono text-ink-muted">{NUMBER.format(g.n)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {limit !== undefined && groups.length > limit && (
        <p className="text-caption text-ink-muted">+{groups.length - limit} more groups</p>
      )}
    </div>
  )
}

/** K chip: hover or focus shows the stat card, click opens the sheet with every group. */
export function StatChip({ stat, onOpen }: { stat: StatRef; onOpen: (t: EvidenceTarget) => void }) {
  const chip = useChipCard(() => onOpen({ kind: 'K', stat }))
  return (
    <HoverCard openDelay={150} closeDelay={80} {...chip.card}>
      <HoverCardTrigger asChild>
        <button
          type="button"
          {...chip.trigger}
          aria-label={`Computed value ${stat.ref}, ${OP_LABEL[stat.op]}${stat.column ? ` of ${stat.column}` : ''}`}
          className={cn(CHIP, 'cursor-pointer hover:bg-edge', FOCUS)}
        >
          <Sigma className="size-3 text-ink-2" strokeWidth={1.5} aria-hidden="true" />
          <RefLabel text={stat.ref} />
        </button>
      </HoverCardTrigger>
      <HoverCardContent align="start" collisionPadding={8} className={CARD}>
        <StatCard stat={stat} limit={PREVIEW_GROUPS} />
      </HoverCardContent>
    </HoverCard>
  )
}

/** Full record or computed value behind an R or K chip. */
export function EvidenceSheet({ target, onClose }: { target: EvidenceTarget | null; onClose: () => void }) {
  const title = target?.kind === 'R' ? target.record.label : target ? `${target.stat.ref}, ${OP_LABEL[target.stat.op]}` : 'Evidence'
  const sub =
    target?.kind === 'R'
      ? `${target.record.entity ? fieldLabel(target.record.entity) + ' · ' : ''}${target.record.ref}`
      : target
        ? `Computed value · ${target.stat.dataset}`
        : ''
  return (
    <Sheet open={target !== null} onOpenChange={(o) => !o && onClose()}>
      <SheetContent className="w-full gap-0 border-edge bg-panel sm:max-w-md" aria-describedby="evidence-sheet-desc">
        <SheetHeader className="gap-1 border-b border-edge p-4 pr-14">
          <SheetTitle className="text-title text-ink">{title}</SheetTitle>
          <SheetDescription id="evidence-sheet-desc" className="text-caption text-ink-2">
            {sub}
          </SheetDescription>
        </SheetHeader>
        <div className="min-h-0 flex-1 overflow-y-auto p-4" data-testid="evidence-sheet-body">
          {target?.kind === 'R' && <RecordBody record={target.record} enabled />}
          {target?.kind === 'K' && <StatCard stat={target.stat} />}
        </div>
      </SheetContent>
    </Sheet>
  )
}
