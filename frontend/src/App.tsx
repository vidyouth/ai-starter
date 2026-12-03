import { lazy, Suspense } from 'react'
import { Route, Routes } from 'react-router-dom'
import { Toaster } from '@/components/ui/sonner'
import { AppShell } from '@/components/shell/app-shell'
import Dashboard from '@/pages/Dashboard'
import Documents from '@/pages/Documents'
import Evals from '@/pages/Evals'
import NotFound from '@/pages/NotFound'
import RunDetailPage from '@/pages/RunDetail'
import Runs from '@/pages/Runs'

// TODO(stub): dev-only timeline fixtures (T50), remove before M2 verify. Tree-shaken from production builds.
const DevTimeline = import.meta.env.DEV ? lazy(() => import('@/pages/DevTimeline')) : null

function App() {
  return (
    <>
    <Toaster position="top-center" />
    <Routes>
      {DevTimeline && (
        <Route path="dev/timeline" element={<Suspense fallback={null}><DevTimeline /></Suspense>} />
      )}
      <Route element={<AppShell />}>
        <Route index element={<Dashboard />} />
        <Route path="documents" element={<Documents />} />
        <Route path="evals" element={<Evals />} />
        <Route path="runs" element={<Runs />} />
        <Route path="runs/:id" element={<RunDetailPage />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
    </>
  )
}

export default App
