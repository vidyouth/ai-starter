import { Route, Routes } from 'react-router-dom'
import { AppShell } from '@/components/shell/app-shell'
import Dashboard from '@/pages/Dashboard'
import Documents from '@/pages/Documents'
import Evals from '@/pages/Evals'
import NotFound from '@/pages/NotFound'
import Runs from '@/pages/Runs'

function App() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<Dashboard />} />
        <Route path="documents" element={<Documents />} />
        <Route path="evals" element={<Evals />} />
        <Route path="runs" element={<Runs />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  )
}

export default App
