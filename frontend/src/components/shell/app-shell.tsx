import { useEffect, useState } from 'react'
import { Outlet } from 'react-router-dom'
import { useDomain } from '@/api/hooks'
import { Sheet, SheetContent, SheetDescription, SheetTitle } from '@/components/ui/sheet'
import { useMediaQuery } from '@/hooks/use-media-query'
import { applyAccent } from '@/lib/accent'
import { CopilotPanel } from './copilot-panel'
import { SidebarContent } from './sidebar'
import { TopBar } from './top-bar'

/**
 * DESIGN 3.0: h-dvh shell, overflow-hidden. Main column and copilot column scroll
 * independently; sidebar, top bar and copilot header/input stay fixed.
 * Below 1024 px the sidebar and copilot become Sheets.
 */
export function AppShell() {
  const isWide = useMediaQuery('(min-width: 1024px)')
  const [navOpen, setNavOpen] = useState(false)
  const [copilotOpen, setCopilotOpen] = useState(false)
  const domain = useDomain()

  const accent = domain.data?.branding.accent
  const appName = domain.data?.branding.app_name
  useEffect(() => {
    if (accent) applyAccent(accent)
  }, [accent])
  useEffect(() => {
    if (appName) document.title = appName
  }, [appName])

  return (
    <div className="flex h-dvh overflow-hidden bg-base text-ink">
      {isWide && (
        <aside aria-label="Sidebar" className="w-[200px] shrink-0 border-r border-edge min-[1440px]:w-[216px]">
          <SidebarContent />
        </aside>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar isCompact={!isWide} onOpenNav={() => setNavOpen(true)} onOpenCopilot={() => setCopilotOpen(true)} />
        <main data-testid="main-scroll" className="min-h-0 flex-1 overflow-y-auto overscroll-contain p-4 lg:p-6">
          <div className="flex flex-col gap-4">
            <Outlet />
          </div>
        </main>
      </div>

      {isWide && (
        <aside aria-label="Copilot" className="w-[360px] shrink-0 border-l border-edge min-[1440px]:w-[400px]">
          <CopilotPanel />
        </aside>
      )}

      {!isWide && (
        <>
          <Sheet open={navOpen} onOpenChange={setNavOpen}>
            <SheetContent
              side="left"
              showCloseButton={false}
              className="gap-0 rounded-r-dialog border-edge bg-panel p-0 data-[side=left]:w-[260px] data-[side=left]:sm:max-w-[260px]"
            >
              <SheetTitle className="sr-only">Navigation</SheetTitle>
              <SheetDescription className="sr-only">Pages and system status</SheetDescription>
              <SidebarContent onNavigate={() => setNavOpen(false)} />
            </SheetContent>
          </Sheet>
          <Sheet open={copilotOpen} onOpenChange={setCopilotOpen}>
            <SheetContent
              side="right"
              showCloseButton={false}
              className="gap-0 border-edge bg-panel p-0 data-[side=right]:w-full data-[side=right]:sm:max-w-[400px]"
            >
              <SheetTitle className="sr-only">Copilot</SheetTitle>
              <SheetDescription className="sr-only">Ask questions about the line</SheetDescription>
              <CopilotPanel onClose={() => setCopilotOpen(false)} />
            </SheetContent>
          </Sheet>
        </>
      )}
    </div>
  )
}
