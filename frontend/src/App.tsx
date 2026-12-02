import { Navigate, Route, Routes } from 'react-router-dom'
import TokenSmoke from '@/pages/TokenSmoke'

function App() {
  return (
    <Routes>
      {/* TODO(stub): temporary token smoke route, removed once the app shell lands */}
      <Route path="/__tokens" element={<TokenSmoke />} />
      <Route path="*" element={<Navigate to="/__tokens" replace />} />
    </Routes>
  )
}

export default App
