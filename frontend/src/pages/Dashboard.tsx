import { Activity, ChartColumn, Database } from 'lucide-react'
import { useDomain } from '@/api/hooks'
import { Bone, EmptyState, ErrorState, Panel, PanelHeader } from '@/components/shell/states'

const SEED_HINT = (
  <>
    No data yet. Run the seed script: <code className="font-mono text-mono">uv run python -m app.cli seed</code>.
  </>
)

/**
 * TODO(stub): shaped empty states for the dashboard. KPI cells, charts and the live feed are
 * driven by /api/domain specs; values arrive with the dashboard task (/api/kpis, /api/charts).
 */
export default function Dashboard() {
  const domain = useDomain()
  const kpis = domain.data?.kpis ?? []
  const charts = domain.data?.charts ?? []
  const eventPlural = domain.data?.vocabulary.event_plural ?? 'incidents'
  const feedTitle = `${eventPlural.charAt(0).toUpperCase()}${eventPlural.slice(1)} (live)`

  return (
    <>
      <Panel aria-label="Key figures">
        {domain.isError ? (
          <ErrorState message="Couldn't load KPIs: domain config unavailable." onRetry={() => void domain.refetch()} />
        ) : domain.isPending ? (
          <div className="grid grid-cols-1 sm:grid-cols-3">
            {[0, 1, 2].map((i) => (
              <div key={i} className="grid gap-3 p-5 sm:border-l sm:border-edge sm:first:border-l-0">
                <Bone className="h-3 w-24" />
                <Bone className="h-9 w-20" />
              </div>
            ))}
          </div>
        ) : kpis.length === 0 ? (
          <EmptyState icon={Database}>{SEED_HINT}</EmptyState>
        ) : (
          <>
            <div className="grid grid-cols-1 sm:grid-cols-3">
              {kpis.slice(0, 3).map((k) => (
                <div
                  key={k.key}
                  className="flex items-baseline justify-between gap-3 p-5 max-sm:px-4 max-sm:py-3 max-sm:border-t max-sm:border-edge max-sm:first:border-t-0 sm:flex-col sm:items-start sm:border-l sm:border-edge sm:first:border-l-0"
                >
                  <span className="text-data text-ink-2">{k.label}</span>
                  <span className="reading text-kpi text-ink-muted" aria-label="No value yet">
                    -
                  </span>
                </div>
              ))}
            </div>
            <p className="border-t border-edge px-5 py-3 text-caption text-ink-muted">{SEED_HINT}</p>
          </>
        )}
      </Panel>

      <div className="grid gap-4 min-[1280px]:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]">
        <div className="flex flex-col gap-4">
          {domain.isError && (
            <Panel aria-label="Charts">
              <ErrorState message="Couldn't load charts: domain config unavailable." onRetry={() => void domain.refetch()} />
            </Panel>
          )}
          {(domain.isPending ? [null, null] : charts.slice(0, 2)).map((c, i) => (
            <Panel key={c?.key ?? i} aria-label={c?.title ?? 'Chart loading'}>
              {c ? (
                <>
                  <PanelHeader title={c.title} caption="No data" />
                  <EmptyState icon={ChartColumn} className="py-12">
                    No readings yet. This chart fills in once data is seeded.
                  </EmptyState>
                </>
              ) : (
                <>
                  <div className="px-4 pt-4">
                    <Bone className="h-4 w-48" />
                  </div>
                  <div className="p-4">
                    <Bone className="h-48 w-full" />
                  </div>
                </>
              )}
            </Panel>
          ))}
        </div>
        <Panel aria-label="Live feed" className="self-start">
          <PanelHeader title={feedTitle} />
          {domain.isPending ? (
            <div className="grid gap-3 p-4">
              {[0, 1, 2, 3, 4].map((i) => (
                <Bone key={i} className="h-9 w-full" />
              ))}
            </div>
          ) : domain.isError ? (
            <ErrorState message="Couldn't load the live feed." onRetry={() => void domain.refetch()} />
          ) : (
            <EmptyState icon={Activity} className="py-12">
              No {eventPlural} in the last 24 h.
            </EmptyState>
          )}
        </Panel>
      </div>
    </>
  )
}
