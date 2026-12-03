import type { Confidence, CriticReport } from '@/api/types'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { cn } from '@/lib/utils'

type Band = Confidence['band']

const BAND_WORD: Record<Band, string> = { high: 'High', medium: 'Medium', low: 'Low' }
const BAND_TEXT: Record<Band, string> = { high: 'text-agent', medium: 'text-warn', low: 'text-danger' }
const BAND_BG: Record<Band, string> = { high: 'bg-agent', medium: 'bg-warn', low: 'bg-danger' }

const TRACK_W = 120
const MARKER_W = 2

/** Analogue-meter scale: three grey zones split at 0.50 and 0.75, a marker at the score. */
export function ConfidenceGauge({ score, band }: { score: number; band: Band }) {
  const clamped = Math.min(1, Math.max(0, score))
  const left = Math.round(clamped * (TRACK_W - MARKER_W))
  return (
    <span
      aria-hidden="true"
      data-testid="confidence-gauge"
      className="relative inline-flex h-3 shrink-0 items-center"
      style={{ width: TRACK_W }}
    >
      <span className="flex h-1.5 w-full gap-px overflow-hidden rounded-chip">
        <span className="h-full bg-control/40" style={{ width: '50%' }} />
        <span className="h-full bg-control/70" style={{ width: '25%' }} />
        <span className="h-full bg-ink-muted/70" style={{ width: '25%' }} />
      </span>
      <span
        data-testid="confidence-marker"
        className={cn('absolute top-0 h-3 rounded-[1px]', BAND_BG[band])}
        style={{ left, width: MARKER_W }}
      />
    </span>
  )
}

interface Row {
  key: string
  label: string
  detail: string
  danger?: boolean
}

/** One row per component that exists; rag-mode runs carry retrieval only. */
export function confidenceRows(c: Confidence, critic: CriticReport | null): Row[] {
  const rows: Row[] = []
  const r = c.components.retrieval
  if (r !== null) rows.push({ key: 'sources', label: 'Sources', detail: `avg similarity ${r.toFixed(2)}` })
  const d = c.components.data
  if (d !== null) rows.push({ key: 'data', label: 'Data', detail: d.toFixed(2) })
  const k = c.components.critic
  if (k !== null) {
    rows.push({
      key: 'numbers',
      label: 'Numbers',
      detail: critic ? `${critic.numbers_verified} of ${critic.numbers_checked} verified` : k.toFixed(2),
    })
  }
  if (c.revisions > 0) rows.push({ key: 'revisions', label: 'Revisions', detail: String(c.revisions) })
  if (c.unverified_cap) {
    rows.push({ key: 'cap', label: 'Capped', detail: 'answer failed the number check', danger: true })
  }
  return rows
}

export function ConfidenceIndicator({ confidence, critic }: { confidence: Confidence; critic: CriticReport | null }) {
  const { band, score } = confidence
  const rows = confidenceRows(confidence, critic)
  const text = `${BAND_WORD[band]} confidence ${score.toFixed(2)}`
  return (
    <Popover>
      <PopoverTrigger asChild>
        <button
          type="button"
          aria-label={`${text}, show breakdown`}
          className="inline-flex min-h-8 items-center gap-2 rounded-control px-1 text-left hover:bg-raised focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-agent"
        >
          <ConfidenceGauge score={score} band={band} />
          <span className="text-caption text-ink-2">
            <span className={cn('font-semibold', BAND_TEXT[band])}>{BAND_WORD[band]} confidence</span>{' '}
            <span className="tabular font-mono text-ink">{score.toFixed(2)}</span>
          </span>
        </button>
      </PopoverTrigger>
      <PopoverContent
        align="start"
        className="w-72 gap-2 rounded-panel border border-edge bg-raised p-3 text-ink ring-0"
        data-testid="confidence-popover"
      >
        <p className="text-caption text-ink-muted">How this score was built</p>
        {rows.length === 0 ? (
          <p className="text-data text-ink-2">{confidence.explanation}</p>
        ) : (
          <dl className="grid gap-1.5">
            {rows.map((row) => (
              <div
                key={row.key}
                data-testid="confidence-row"
                className="grid grid-cols-[5.5rem_minmax(0,1fr)] items-baseline gap-2 text-data"
              >
                <dt className={row.danger ? 'text-danger' : 'text-ink-2'}>{row.label}</dt>
                <dd className={cn('tabular m-0', row.danger ? 'text-danger' : 'text-ink')}>{row.detail}</dd>
              </div>
            ))}
          </dl>
        )}
      </PopoverContent>
    </Popover>
  )
}

/** Refused runs show no gauge: a muted line, the nearest sources are listed beneath it. */
export function RefusalNote() {
  return (
    <p className="text-caption text-ink-muted" data-testid="refusal-note">
      Not enough evidence
    </p>
  )
}
