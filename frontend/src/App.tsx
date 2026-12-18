import { lazy, Suspense, type ReactNode } from 'react'
import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { useAuth } from './lib/auth'
import { SimProvider } from './lib/sim'
import Login from './pages/Login'
import { Shell } from './components/Shell'
import { Loading } from './components/ui'
const Admin = lazy(() => import('./pages/Admin'))
const HeatScan = lazy(() => import('./pages/HeatScan'))
const HeatSense = lazy(() => import('./pages/HeatSense'))
const HeatAlert = lazy(() => import('./pages/HeatAlert'))
const HeatDiagnose = lazy(() => import('./pages/HeatDiagnose'))
const Settings = lazy(() => import('./pages/Settings'))
const HeatAction = lazy(() => import('./pages/HeatAction'))
const Copilot = lazy(() => import('./pages/Copilot'))
const Reports = lazy(() => import('./pages/Reports'))
const Scenarios = lazy(() => import('./pages/Scenarios'))
const HeatForecast = lazy(() => import('./pages/HeatForecast'))
const HeatFix = lazy(() => import('./pages/HeatFix'))
const HeatROI = lazy(() => import('./pages/HeatROI'))
const Budget = lazy(() => import('./pages/Budget'))
import Overview from './pages/Overview'

function RequireAuth({ children }: { children: ReactNode }) {
  const { user, ready } = useAuth()
  const loc = useLocation()
  if (!ready) return <div className="flex h-full items-center justify-center text-sm text-ink-3">Loading…</div>
  if (!user) return <Navigate to="/login" replace state={{ from: loc.pathname }} />
  return <>{children}</>
}

function AdminOnly({ children }: { children: ReactNode }) {
  const { isAdmin } = useAuth()
  if (!isAdmin) return (
    <div className="panel mx-auto mt-10 max-w-lg p-6 text-center">
      <h1 className="text-lg font-semibold">Admin access needed</h1>
      <p className="mt-2 text-sm text-ink-2">Your Facility Manager account can't open this page. Ask an Admin if you need a change here.</p>
    </div>
  )
  return <>{children}</>
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/*" element={<RequireAuth><SimProvider><Workspace /></SimProvider></RequireAuth>} />
    </Routes>
  )
}

function Workspace() {
  return (
    <Shell>
      <Suspense fallback={<Loading />}>
      <Routes>
        <Route path="/" element={<Overview />} />
        <Route path="/heatscan" element={<HeatScan />} />
        <Route path="/heatsense" element={<HeatSense />} />
        <Route path="/heatalert" element={<HeatAlert />} />
        <Route path="/heatforecast" element={<HeatForecast />} />
        <Route path="/scenarios" element={<AdminOnly><Scenarios /></AdminOnly>} />
        <Route path="/heatdiagnose" element={<HeatDiagnose />} />
        <Route path="/heatfix" element={<HeatFix />} />
        <Route path="/heatroi" element={<HeatROI />} />
        <Route path="/budget" element={<Budget />} />
        <Route path="/copilot" element={<Copilot />} />
        <Route path="/heataction" element={<HeatAction />} />
        <Route path="/reports" element={<Reports />} />
        <Route path="/settings" element={<AdminOnly><Settings /></AdminOnly>} />
        <Route path="/admin" element={<AdminOnly><Admin /></AdminOnly>} />
        <Route path="*" element={<Overview />} />
      </Routes>
      </Suspense>
    </Shell>
  )
}
