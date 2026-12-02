import { Menu, MessageSquare } from 'lucide-react'
import { useLocation } from 'react-router-dom'
import { useDomain, useHealth } from '@/api/hooks'
import { Button } from '@/components/ui/button'
import { NAV_ITEMS } from './nav'
import { Bone } from './states'

type LiveState = 'live' | 'offline'

/**
 * TODO(stub): Realtime status slot. Until the Supabase Realtime hook lands this reflects
 * /health reachability only ("Reconnecting..." arrives with the Realtime hook).
 */
function LiveStatus({ state, asOf }: { state: LiveState; asOf: string | null }) {
  const live = state === 'live'
  return (
    <div className="flex items-center gap-4 whitespace-nowrap text-data text-ink-2">
      <span role="status" className="inline-flex items-center gap-1.5">
        <i aria-hidden="true" className={`size-[7px] rounded-full ${live ? 'bg-success' : 'bg-control'}`} />
        <span>{live ? 'Live' : <>Offline<span className="max-sm:hidden">, showing last data</span></>}</span>
      </span>
      {asOf && <span className="tabular hidden text-ink-muted sm:inline">as of {asOf}</span>}
    </div>
  )
}

export function TopBar({
  isCompact,
  onOpenNav,
  onOpenCopilot,
}: {
  isCompact: boolean
  onOpenNav: () => void
  onOpenCopilot: () => void
}) {
  const { pathname } = useLocation()
  const item = NAV_ITEMS.find((n) => (n.end ? pathname === n.to : pathname.startsWith(n.to))) ?? NAV_ITEMS[0]
  const domain = useDomain()
  const health = useHealth()
  const asOf = health.dataUpdatedAt
    ? new Date(health.dataUpdatedAt).toLocaleTimeString('en-GB', { hour12: false })
    : null

  return (
    <header className="flex min-h-16 shrink-0 items-center justify-between gap-3 border-b border-edge px-4 py-2 lg:px-6">
      <div className="flex min-w-0 items-center gap-2">
        {isCompact && (
          <Button
            variant="ghost"
            size="icon-lg"
            aria-label="Open navigation"
            onClick={onOpenNav}
            className="-ml-2 text-ink-2"
          >
            <Menu className="size-5" strokeWidth={1.5} />
          </Button>
        )}
        <div className="min-w-0">
          <h1 className="truncate text-title-lg text-ink">{item.title}</h1>
          {domain.isPending ? (
            <Bone className="mt-1 h-3 w-40" />
          ) : (
            <p className="truncate text-caption text-ink-muted">{domain.data?.branding.tagline ?? ' '}</p>
          )}
        </div>
      </div>
      <div className="flex shrink-0 items-center gap-3">
        <LiveStatus state={health.isError ? 'offline' : 'live'} asOf={asOf} />
        {isCompact && (
          <Button
            variant="outline"
            onClick={onOpenCopilot}
            className="h-9 gap-1.5 rounded-control border-control px-3 text-data text-ink"
          >
            <MessageSquare className="size-4" strokeWidth={1.5} aria-hidden="true" />
            Ask copilot
          </Button>
        )}
      </div>
    </header>
  )
}
