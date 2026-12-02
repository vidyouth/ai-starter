import { NavLink } from 'react-router-dom'
import { useDomain, useHealth } from '@/api/hooks'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import { BrandIcon } from './brand-icon'
import { NAV_ITEMS } from './nav'
import { Bone } from './states'

function Brand() {
  const { data, isPending } = useDomain()
  return (
    <div className="flex h-16 shrink-0 items-center gap-2.5 border-b border-edge px-4">
      <div className="grid size-7 shrink-0 place-items-center rounded-control bg-raised text-ink">
        <BrandIcon name={data?.branding.icon} className="size-4" />
      </div>
      {isPending ? (
        <div className="grid gap-1.5">
          <Bone className="h-3.5 w-28" />
          <Bone className="h-3 w-20" />
        </div>
      ) : (
        <div className="min-w-0">
          <b className="block truncate text-title text-ink">{data?.branding.app_name ?? 'Ops Copilot'}</b>
          <span className="block truncate text-caption text-ink-muted">
            {data ? data.id : 'Domain unavailable'}
          </span>
        </div>
      )}
    </div>
  )
}

function Nav({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <nav aria-label="Main" className="flex flex-col gap-0.5 px-2 py-3">
      {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
        <NavLink
          key={to}
          to={to}
          end={end}
          onClick={onNavigate}
          className={({ isActive }) =>
            cn(
              'relative flex h-9 items-center gap-2.5 rounded-control px-2.5 text-body text-ink-2 transition-colors duration-(--duration-state) hover:bg-raised hover:text-ink',
              isActive &&
                "bg-raised font-medium text-ink before:absolute before:inset-y-2 before:-left-2 before:w-0.5 before:rounded-sm before:bg-ink before:content-['']",
            )
          }
        >
          <Icon className="size-5" strokeWidth={1.5} aria-hidden="true" />
          {label}
        </NavLink>
      ))}
    </nav>
  )
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <>
      <dt className="text-ink-muted">{label}</dt>
      <dd className="m-0 min-w-0 truncate text-right text-ink-2">{children}</dd>
    </>
  )
}

/** System status from GET /health (DESIGN 3.1 sidebar footer). */
function SystemStatus() {
  const { data, isPending, isError, refetch, isFetching } = useHealth()

  if (isPending) {
    return (
      <div className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-2" aria-label="System status loading">
        {[0, 1, 2].map((i) => (
          <div key={i} className="contents">
            <Bone className="h-3 w-14" />
            <Bone className="ml-auto h-3 w-20" />
          </div>
        ))}
      </div>
    )
  }
  if (isError) {
    return (
      <div role="alert" className="grid gap-2">
        <p className="text-caption text-danger">Backend unreachable. Status unavailable.</p>
        <Button
          variant="outline"
          size="sm"
          disabled={isFetching}
          onClick={() => void refetch()}
          className="w-fit rounded-control border-control"
        >
          Retry
        </Button>
      </div>
    )
  }
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1.5 text-caption" aria-label="System status">
      <Row label="LLM">
        <span className="font-mono text-[11.5px]">{data.llm.model}</span>
      </Row>
      <Row label="Database">
        {data.db.ok ? (
          <span className="tabular">{data.db.latency_ms ?? '-'} ms</span>
        ) : (
          <span className="text-danger">Unavailable</span>
        )}
      </Row>
      <Row label="Domain">{data.domain}</Row>
      {data.demo_mode && (
        <Row label="Demo replay">
          <Badge variant="outline" className="h-4 rounded-chip border-edge px-1.5 text-caption text-ink-2">
            {data.recordings} recordings
          </Badge>
        </Row>
      )}
    </dl>
  )
}

export function SidebarContent({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <div className="flex h-full min-h-0 flex-col bg-panel">
      <Brand />
      <div className="min-h-0 flex-1 overflow-y-auto">
        <Nav onNavigate={onNavigate} />
      </div>
      <div className="shrink-0 border-t border-edge p-4">
        <SystemStatus />
      </div>
    </div>
  )
}
