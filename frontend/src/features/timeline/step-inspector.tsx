import { ChevronRight } from 'lucide-react'
import type { JsonScalar, QueryRecordsResult, SearchDocsResult, StatRef } from '@/api/types'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import type { TimelineStep } from './types'

type Preview = NonNullable<TimelineStep['preview']>

function isChunks(p: Preview): p is SearchDocsResult {
  return 'chunks' in p
}
function isRows(p: Preview): p is QueryRecordsResult {
  return 'rows' in p
}

function scalar(v: unknown): string {
  if (v === null || v === undefined) return '-'
  if (typeof v === 'string') return v
  if (typeof v === 'number' || typeof v === 'boolean') return String(v)
  return JSON.stringify(v)
}

/** True when there is anything to show behind the toggle. */
export function hasInspectable(step: TimelineStep): boolean {
  return step.kind === 'tool' && (step.preview !== null || (step.args !== null && Object.keys(step.args).length > 0))
}

const TH = 'px-2 py-1 text-left text-caption font-normal text-ink-2'
const TD = 'px-2 py-1 align-top'

function ChunksPreview({ p }: { p: SearchDocsResult }) {
  if (p.chunks.length === 0) return <p className="text-ink-muted">No chunks passed the similarity threshold.</p>
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-caption">
        <thead>
          <tr className="border-b border-edge">
            <th className={TH}>Ref</th>
            <th className={TH}>Source</th>
            <th className={`${TH} text-right`}>Similarity</th>
          </tr>
        </thead>
        <tbody>
          {p.chunks.map((c) => (
            <tr key={c.ref} className="border-b border-edge last:border-b-0">
              <td className={`${TD} font-mono text-ink`}>{c.ref}</td>
              <td className={`${TD} text-ink-2`}>
                <span className="text-ink">{c.doc_title}</span>
                {c.heading_path.length > 0 && <span> › {c.heading_path.join(' › ')}</span>}
                {c.page !== null && <span className="tabular"> (p. {c.page})</span>}
                <span className="mt-0.5 line-clamp-2 block text-ink-muted">{c.content}</span>
              </td>
              <td className={`${TD} tabular text-right font-mono text-ink`}>{c.similarity.toFixed(2)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {p.dropped_below_threshold > 0 && (
        <p className="px-2 pt-1 text-ink-muted">{p.dropped_below_threshold} more below the similarity threshold.</p>
      )}
    </div>
  )
}

function RowsPreview({ p }: { p: QueryRecordsResult }) {
  if (p.rows.length === 0) return <p className="text-ink-muted">The query returned no rows.</p>
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-caption">
        <thead>
          <tr className="border-b border-edge">
            {p.columns.map((c) => <th key={c} className={`${TH} whitespace-nowrap font-mono`}>{c}</th>)}
          </tr>
        </thead>
        <tbody>
          {p.rows.map((row, i) => (
            <tr key={i} className="border-b border-edge last:border-b-0">
              {p.columns.map((c) => (
                <td key={c} className={`${TD} whitespace-nowrap font-mono ${typeof row[c] === 'number' ? 'tabular text-right' : ''} text-ink-2`}>
                  {scalar(row[c] as JsonScalar | undefined)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="tabular px-2 pt-1 text-ink-muted">
        Showing {p.rows.length} of {p.row_count} rows{p.truncated ? ', truncated' : ''}
      </p>
    </div>
  )
}

function StatPreview({ p }: { p: StatRef }) {
  return (
    <div className="grid gap-1">
      <p className="text-ink-2">{p.description}</p>
      <p className="tabular font-mono text-ink">
        {p.ref} {p.op}{p.column ? `(${p.column})` : ''} = {p.value === null ? '-' : p.value}{p.unit ? ` ${p.unit}` : ''}, n = {p.n}
      </p>
      {p.groups && p.groups.length > 0 && (
        <ul className="grid gap-0.5">
          {p.groups.map((g, i) => (
            <li key={i} className="tabular font-mono text-ink-2">{JSON.stringify(g)}</li>
          ))}
        </ul>
      )}
    </div>
  )
}

/** Expandable arguments and result preview of a tool step (run detail only). */
export function StepInspector({ step }: { step: TimelineStep }) {
  if (!hasInspectable(step)) return null
  const args = step.args ? Object.entries(step.args) : []
  const p = step.preview
  return (
    <Collapsible>
      <CollapsibleTrigger className="group/inspect mt-1 inline-flex items-center gap-1 rounded-control text-caption text-ink-2 outline-none hover:text-ink focus-visible:ring-2 focus-visible:ring-agent">
        <ChevronRight aria-hidden className="size-3 transition-transform duration-[var(--duration-state)] group-data-[state=open]/inspect:rotate-90" />
        <span className="group-data-[state=open]/inspect:hidden">Show arguments and result</span>
        <span className="hidden group-data-[state=open]/inspect:inline">Hide arguments and result</span>
      </CollapsibleTrigger>
      <CollapsibleContent>
        <div className="mt-1.5 grid min-w-0 gap-2 rounded-control border border-edge bg-panel p-2" data-testid="step-inspector">
          {args.length > 0 && (
            <section aria-label="Arguments" className="min-w-0">
              <h4 className="mb-1 text-caption text-ink-muted">Arguments</h4>
              <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-0.5 font-mono text-[11.5px]">
                {args.map(([k, v]) => (
                  <div key={k} className="contents">
                    <dt className="text-ink-muted">{k}</dt>
                    <dd className="break-words text-ink">{typeof v === 'string' ? v : JSON.stringify(v)}</dd>
                  </div>
                ))}
              </dl>
            </section>
          )}
          {p && (
            <section aria-label="Result preview" className="min-w-0">
              <h4 className="mb-1 text-caption text-ink-muted">Result</h4>
              {isChunks(p) ? <ChunksPreview p={p} /> : isRows(p) ? <RowsPreview p={p} /> : <StatPreview p={p} />}
            </section>
          )}
          {!p && <p className="text-caption text-ink-muted">No result preview was stored for this step.</p>}
        </div>
      </CollapsibleContent>
    </Collapsible>
  )
}
