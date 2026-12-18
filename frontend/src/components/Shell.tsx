import { useEffect, useRef, useState, type ReactNode } from 'react'
import { NavLink, useLocation, useNavigate } from 'react-router-dom'
import {
  Bot, ChevronDown, ClipboardList, FileText, CloudSun, FlaskConical, FastForward, Gauge, IndianRupee, LayoutDashboard, LogOut, Map as MapIcon, Menu, Pause,
  PiggyBank, Play, RotateCcw, Settings, ShieldCheck, Siren, Stethoscope, Thermometer, Wrench, X,
} from 'lucide-react'
import { roleLabel, useAuth } from '../lib/auth'
import { useSim } from '../lib/sim'
import { fmtLong, fmtTime } from '../lib/format'
import { ErrorBox } from './ui'
import { NotificationBell } from './Notifications'
import { Tour, TourButton, initialTourStep } from './Tour'

export const NAV: { to: string; label: string; hint?: string; icon: typeof LayoutDashboard; ready: boolean; admin?: boolean }[] = [
  { to: '/', label: 'Overview', icon: LayoutDashboard, ready: true },
  { to: '/heatscan', label: 'HeatScan', hint: 'Industrial map', icon: MapIcon, ready: true },
  { to: '/heatsense', label: 'HeatSense', hint: 'Temperature monitoring', icon: Thermometer, ready: true },
  { to: '/heatforecast', label: 'HeatForecast', hint: 'KINFRA weather', icon: CloudSun, ready: true },
  { to: '/heatalert', label: 'HeatAlert', hint: 'Risk alerts', icon: Siren, ready: true },
  { to: '/heatdiagnose', label: 'HeatDiagnose', hint: 'Cause analysis', icon: Stethoscope, ready: true },
  { to: '/heatfix', label: 'HeatFix', hint: 'Intervention simulator', icon: Wrench, ready: true },
  { to: '/heatroi', label: 'HeatROI', hint: 'Financial analysis', icon: IndianRupee, ready: true },
  { to: '/budget', label: 'Budget Optimiser', icon: PiggyBank, ready: true },
  { to: '/copilot', label: 'AI Copilot', hint: 'Ask in plain words', icon: Bot, ready: true },
  { to: '/heataction', label: 'HeatAction', hint: 'Work orders', icon: ClipboardList, ready: true },
  { to: '/reports', label: 'Reports', hint: 'PDF and CSV', icon: FileText, ready: true },
  { to: '/scenarios', label: 'Scenarios', hint: 'Demo scenario controller', icon: FlaskConical, ready: true, admin: true },
  { to: '/settings', label: 'Settings', hint: 'Alert thresholds', icon: Settings, ready: true, admin: true },
  { to: '/admin', label: 'Admin', hint: 'Users, buildings, activity', icon: ShieldCheck, ready: true, admin: true },
]

function Logo() {
  return (
    <div className="flex items-center gap-2.5 px-2">
      <svg viewBox="0 0 32 32" className="h-8 w-8 shrink-0" aria-hidden>
        <rect width="32" height="32" rx="8" fill="#B71C1C" />
        <path d="M5 23 L16 9 L27 23 Z" fill="none" stroke="#fff" strokeWidth="2.4" strokeLinejoin="round" />
        <path d="M12 23c0-3 2-3.6 2-6 1.8 1.2 2.6 2.4 2.6 4 .8-.6 1.2-1.4 1.3-2.4 1.2 1.3 1.9 2.6 1.9 4.4" fill="none" stroke="#FFB4A8" strokeWidth="1.7" strokeLinecap="round" />
      </svg>
      <div className="leading-tight">
        <div className="text-[1.05rem] font-bold tracking-tight">Heat<span className="text-brand">Shed</span></div>
        <div className="text-[10.5px] text-ink-3">Industrial heat intelligence</div>
      </div>
    </div>
  )
}

function SideNav({ onNavigate }: { onNavigate?: () => void }) {
  const { summary } = useSim()
  const { isAdmin } = useAuth()
  const needAck = summary?.needs_acknowledgement ?? 0
  return (
    <nav className="flex flex-col gap-0.5" aria-label="Main">
      {NAV.filter((n) => isAdmin || !n.admin).map(({ to, label, hint, icon: Icon, ready }) => (
        <NavLink key={to} to={to} end={to === '/'} onClick={onNavigate}
          className={({ isActive }) =>
            `group relative flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition-colors ${
              isActive ? 'bg-gradient-to-r from-brand/90 to-crimson/80 font-medium text-white shadow-[0_6px_20px_-8px_rgba(229,57,53,.7)]'
                : 'text-ink-2 hover:bg-white/5 hover:text-ink'}`}>
          <Icon size={17} className="shrink-0" />
          <span className="min-w-0 flex-1 truncate">{label}{hint && <span className="sr-only"> – {hint}</span>}</span>
          {to === '/heatalert' && needAck > 0 && (
            <span className="num rounded-md bg-lv-red px-1.5 text-[11px] font-semibold text-white">{needAck}</span>
          )}
          {!ready && <span className="rounded bg-white/5 px-1.5 text-[10px] text-ink-3">Soon</span>}
        </NavLink>
      ))}
    </nav>
  )
}

function SimControls() {
  const { sim, playing, busy, togglePlay, advance, reset } = useSim()
  const { isAdmin } = useAuth()
  if (!sim) return null
  const atEnd = sim.cursor_ts >= sim.end_ts
  return (
    <div className="flex items-center gap-1.5 sm:gap-2" title={isAdmin ? undefined : 'The plant clock is controlled by an Admin'}>
      <div className="glass flex items-center gap-2 px-2.5 py-1.5 sm:gap-3 sm:px-3">
        <span className={`h-2 w-2 rounded-full ${playing ? 'animate-pulse bg-hi' : 'bg-ink-3'}`} />
        <div className="leading-tight">
          <div className="num text-sm font-semibold whitespace-nowrap">{fmtTime(sim.cursor_ts)} <span className="hidden font-normal text-ink-2 sm:inline">{fmtLong(sim.cursor_ts)}</span><span className="font-normal text-ink-2 sm:hidden">{fmtLong(sim.cursor_ts).slice(4, 10)}</span></div>
          <div className="hidden text-[10.5px] text-ink-3 sm:block">Simulated plant clock</div>
        </div>
      </div>
      {isAdmin && <>
      <button className="btn btn-primary w-9 justify-center px-0" onClick={togglePlay} disabled={atEnd}
        aria-label={playing ? 'Pause simulation' : 'Play simulation'} title={playing ? 'Pause' : 'Play (1 hour every 1.4 s)'}>
        {playing ? <Pause size={16} /> : <Play size={16} />}
      </button>
      <button className="btn hidden sm:inline-flex" onClick={() => advance(1)} disabled={busy || atEnd} title="Advance 1 hour">+1 h</button>
      <button className="btn hidden sm:inline-flex" onClick={() => advance(6)} disabled={busy || atEnd} title="Advance 6 hours">
        <FastForward size={15} />6 h
      </button>
      <button className="btn w-9 justify-center px-0" onClick={reset} disabled={busy} aria-label="Reset demo" title="Reset to demo start">
        <RotateCcw size={15} />
      </button>
      </>}
    </div>
  )
}

function UserMenu() {
  const { user, signOut } = useAuth()
  const nav = useNavigate()
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const close = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false) }
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [])
  if (!user) return null
  const initials = user.name.split(' ').map((w) => w[0]).slice(0, 2).join('').toUpperCase()
  return (
    <div className="relative" ref={ref}>
      <button className="btn gap-2 pr-2 pl-1.5" onClick={() => setOpen((o) => !o)} aria-haspopup="menu" aria-expanded={open}>
        <span className={`flex h-6 w-6 items-center justify-center rounded-md text-[11px] font-semibold ${user.role === 'admin' ? 'bg-brand text-white' : 'bg-lv-orange text-black'}`}>{initials}</span>
        <span className="hidden text-left leading-tight 2xl:block"><span className="block text-xs">{user.name}</span><span className="block text-[10px] text-ink-3">{roleLabel(user.role)}</span></span>
        <ChevronDown size={14} className="text-ink-3" />
      </button>
      {open && (
        <div role="menu" className="absolute right-0 mt-2 w-64 rounded-xl border border-line-2 bg-sidebar p-1.5 shadow-2xl">
          <div className="px-3 py-2"><div className="text-sm font-medium">{user.name}</div><div className="text-xs text-ink-2">{user.email}</div>
            <div className="mt-1 text-xs text-ink-3">{roleLabel(user.role)}{user.role === 'manager' ? ` · ${user.building_ids.length} buildings` : ''}</div></div>
          <div className="my-1 border-t border-line" />
          <button role="menuitem" className="flex w-full items-center gap-2 rounded-md px-3 py-2 text-sm hover:bg-white/5"
            onClick={async () => { await signOut(); nav('/login') }}><LogOut size={15} />Sign out</button>
        </div>
      )}
    </div>
  )
}

function ScenarioBanner() {
  const { scenario } = useSim()
  const { isAdmin } = useAuth()
  if (!scenario) return null
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-lv-orange/40 bg-[repeating-linear-gradient(135deg,rgba(255,138,61,.14)_0_12px,rgba(255,138,61,.06)_12px_24px)] px-4 py-2 text-xs lg:px-6" role="status">
      <span className="rounded bg-lv-orange px-1.5 py-0.5 font-bold tracking-wider text-black">SIMULATED</span>
      <span className="text-ink"><b>Scenario #{scenario.id}: {scenario.label}</b> is running from {fmtTime(scenario.start_sim_ts)} {fmtLong(scenario.start_sim_ts).slice(4, 10)} to {fmtTime(scenario.end_sim_ts)} {fmtLong(scenario.end_sim_ts).slice(4, 10)}.</span>
      <span className="text-ink-2">Weather and readings are invented for this test. Nothing here is a real event.</span>
      {isAdmin && <NavLink to="/scenarios" className="ml-auto text-hi hover:underline">Scenario controller</NavLink>}
    </div>
  )
}

function TopBar({ onMenu, onTour }: { onMenu: () => void; onTour: () => void }) {
  const { openAlerts, buildings } = useSim()
  const red = buildings.filter((b) => b.current.level === 3).length
  const loc = useLocation()
  const page = NAV.find((n) => n.to === loc.pathname)
  return (
    <header className="sticky top-0 z-[1000] flex items-center gap-2 sm:gap-3 border-b border-line bg-bg/85 px-4 py-2.5 backdrop-blur lg:px-6">
      <button className="btn w-9 justify-center px-0 lg:hidden" onClick={onMenu} aria-label="Open navigation"><Menu size={17} /></button>
      <div className="hidden min-w-0 items-center gap-2 md:flex">
        <span className="rounded-md bg-brand/15 px-2 py-1 text-[10.5px] font-semibold tracking-wider whitespace-nowrap text-hi">DEMO MODE</span>
        <span className="hidden rounded-md border border-line-2 bg-card px-2.5 py-1 text-xs whitespace-nowrap text-ink-2 2xl:inline">
          <span className="text-ink">HeatShed Demo Estate</span> · fictional
        </span>
        {page?.hint && <span className="hidden text-xs whitespace-nowrap text-ink-3 2xl:inline">{page.hint}</span>}
      </div>
      <div className="ml-auto flex items-center gap-1.5 sm:gap-2">
        <span className={`hidden items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium whitespace-nowrap xl:inline-flex ${red ? 'bg-lv-red/15 text-lv-red' : 'bg-white/5 text-ink-2'}`}>
          <Gauge size={14} />{red} in severe heat
        </span>
        <NavLink to="/heatalert?status=open" className="btn hidden px-2 sm:inline-flex sm:px-3" title="Active alerts">
          <Siren size={15} />
          <span className="num">{openAlerts.length}</span>
          <span className="hidden lg:inline">active</span>
        </NavLink>
        <TourButton onStart={onTour} />
        <NotificationBell />
        <SimControls />
        <UserMenu />
      </div>
    </header>
  )
}

export function Shell({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false)
  const [tour, setTour] = useState<number | null>(() => (new URLSearchParams(window.location.search).get('tour') === '1' ? 0 : initialTourStep()))
  const { error } = useSim()
  return (
    <div className="flex min-h-full">
      <aside className="sticky top-0 hidden h-screen w-60 shrink-0 flex-col gap-6 border-r border-line bg-sidebar px-3 py-5 lg:flex">
        <Logo />
        <SideNav />
        <div className="mt-auto rounded-xl border border-line bg-white/[0.02] p-3 text-[11px] leading-relaxed text-ink-3">
          Demo data is synthetic or simulated. Alert thresholds are demo settings, not safety standards.
        </div>
      </aside>
      {open && (
        <div className="fixed inset-0 z-[2000] lg:hidden" role="dialog" aria-modal>
          <div className="absolute inset-0 bg-black/60" onClick={() => setOpen(false)} />
          <aside className="absolute inset-y-0 left-0 flex w-64 flex-col gap-6 bg-sidebar px-3 py-5">
            <div className="flex items-center justify-between"><Logo />
              <button className="btn w-9 justify-center px-0" onClick={() => setOpen(false)} aria-label="Close navigation"><X size={16} /></button>
            </div>
            <SideNav onNavigate={() => setOpen(false)} />
          </aside>
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar onMenu={() => setOpen(true)} onTour={() => setTour(0)} />
        <ScenarioBanner />
        <main className="mx-auto w-full max-w-[1600px] flex-1 px-4 py-5 lg:px-6">
          {error && <div className="mb-4"><ErrorBox message={error} /></div>}
          {children}
        </main>
        <Tour step={tour} setStep={setTour} />
      </div>
    </div>
  )
}
