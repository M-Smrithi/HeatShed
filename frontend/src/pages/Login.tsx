import { useEffect, useState, type FormEvent } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { Eye, EyeOff, LogIn, ShieldCheck, UserCog } from 'lucide-react'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { heatColor } from '../lib/format'

/** Decorative estate graphic: a grid of sheds coloured on a heat ramp (illustrative only). */
function EstateArt() {
  const sheds = [
    [8, 10, 20, 14, 31], [34, 10, 26, 14, 35], [66, 10, 22, 16, 33], [94, 10, 20, 14, 29],
    [8, 34, 22, 16, 30], [36, 34, 22, 16, 36], [64, 34, 20, 14, 28], [90, 32, 26, 20, 34],
    [8, 60, 20, 14, 32], [34, 60, 20, 14, 29], [60, 60, 18, 12, 27.5], [84, 58, 24, 16, 36.5],
    [8, 84, 26, 18, 34], [40, 84, 20, 14, 30], [66, 84, 16, 10, 28.5], [88, 84, 22, 12, 31],
  ]
  return (
    <svg viewBox="0 0 124 104" className="h-full w-full" aria-hidden>
      {[29, 55, 79].map((y) => <rect key={y} x="2" y={y} width="120" height="3" fill="#1f2228" />)}
      {sheds.map(([x, y, w, h, t], i) => (
        <g key={i}>
          <rect x={x} y={y} width={w} height={h} rx="1" fill={heatColor(t, 27, 37)} opacity="0.9" />
          <rect x={x} y={y} width={w} height={h * 0.35} rx="1" fill="#fff" opacity="0.06" />
        </g>
      ))}
    </svg>
  )
}

export default function Login() {
  const { user, signIn, demoSignIn, notice, clearNotice } = useAuth()
  const loc = useLocation()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [show, setShow] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [info, setInfo] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [demo, setDemo] = useState<{ demo_mode: boolean; session_hours: number; demo_accounts: { email: string; name: string; role: string }[] } | null>(null)

  useEffect(() => { api.authConfig().then(setDemo).catch(() => setErr('Cannot reach the HeatShed backend. Is it running on port 8000?')) }, [])
  if (user) {
    const from = (loc.state as { from?: string } | null)?.from ?? '/'
    const adminOnly = from.startsWith('/admin') || from.startsWith('/settings')
    return <Navigate to={adminOnly && user.role !== 'admin' ? '/' : from} replace />
  }

  async function submit(e: FormEvent) {
    e.preventDefault(); setErr(null); setBusy(true); clearNotice()
    try { await signIn(email, password) } catch (x) { setErr((x as Error).message) }
    setBusy(false)
  }
  async function demoGo(role: 'admin' | 'manager') {
    setErr(null); setBusy(true); clearNotice()
    try { await demoSignIn(role) } catch (x) { setErr((x as Error).message) }
    setBusy(false)
  }

  return (
    <div className="grid min-h-full lg:grid-cols-[1.1fr_1fr]">
      <div className="relative hidden overflow-hidden border-r border-line bg-sidebar lg:flex lg:flex-col">
        <div className="absolute inset-0 bg-[radial-gradient(circle_at_70%_30%,rgba(229,57,53,.25),transparent_55%)]" />
        <div className="relative flex items-center gap-2.5 px-10 pt-10">
          <img src="/heatshed.svg" alt="" className="h-9 w-9" />
          <span className="text-xl font-bold tracking-tight">Heat<span className="text-brand">Shed</span></span>
        </div>
        <div className="relative mx-10 mt-10 max-w-md">
          <h1 className="text-4xl leading-[1.08] font-semibold tracking-tight">Find hot factory sheds. Protect the people inside. Fix what pays back first.</h1>
          <p className="mt-4 text-ink-2">Industrial heat intelligence for estate managers: screening, live heat-risk alerts, cause analysis and cooling investment planning.</p>
        </div>
        <div className="relative mx-10 mt-auto mb-10 h-[38vh] max-h-80">
          <EstateArt />
          <p className="mt-2 text-[11px] text-ink-3">Illustration of the fictional demo estate.</p>
        </div>
      </div>

      <div className="flex items-center justify-center px-5 py-10">
        <div className="w-full max-w-sm">
          <div className="mb-8 flex items-center gap-2.5 lg:hidden">
            <img src="/heatshed.svg" alt="" className="h-9 w-9" />
            <span className="text-xl font-bold">Heat<span className="text-brand">Shed</span></span>
          </div>
          <h2 className="text-2xl font-semibold tracking-tight">Sign in</h2>
          <p className="mt-1 text-sm text-ink-2">Use your HeatShed account.</p>
          {notice && <div className="mt-5 rounded-lg border border-lv-yellow/40 bg-lv-yellow/10 px-3 py-2 text-sm text-amber-200">{notice}</div>}
          {err && <div role="alert" className="mt-5 rounded-lg border border-lv-red/40 bg-lv-red/10 px-3 py-2 text-sm text-red-200">{err}</div>}
          {info && <div className="mt-5 rounded-lg border border-line-2 bg-card px-3 py-2 text-sm text-ink-2">{info}</div>}
          <form className="mt-6 space-y-4" onSubmit={submit}>
            <label className="block">
              <span className="mb-1.5 block text-sm text-ink-2">Email</span>
              <input id="login-email" type="email" autoComplete="username" required className="field h-11 w-full" value={email} onChange={(e) => setEmail(e.target.value)} />
            </label>
            <label className="block">
              <span className="mb-1.5 flex items-center justify-between text-sm text-ink-2">Password
                <button type="button" className="text-xs text-hi hover:underline" onClick={async () => setInfo((await api.forgotPassword()).message)}>Forgot password?</button>
              </span>
              <span className="relative block">
                <input id="login-password" type={show ? 'text' : 'password'} autoComplete="current-password" required className="field h-11 w-full pr-11"
                  value={password} onChange={(e) => setPassword(e.target.value)} />
                <button type="button" onClick={() => setShow((s) => !s)} className="absolute inset-y-0 right-0 flex w-11 items-center justify-center text-ink-2 hover:text-ink"
                  aria-label={show ? 'Hide password' : 'Show password'}>{show ? <EyeOff size={17} /> : <Eye size={17} />}</button>
              </span>
            </label>
            <button className="btn btn-primary h-11 w-full justify-center text-[0.95rem]" disabled={busy}><LogIn size={17} />{busy ? 'Signing in…' : 'Sign in'}</button>
          </form>

          {demo?.demo_mode && (
            <div className="mt-8 rounded-xl border border-brand/30 bg-brand/[0.06] p-4">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold tracking-wide text-hi uppercase">Demo mode</span>
                <span className="text-[11px] text-ink-3">Fictional estate · simulated data</span>
              </div>
              <p className="mt-1 text-sm text-ink-2">Explore without a password:</p>
              <div className="mt-3 grid gap-2">
                <button className="btn h-11 justify-start" disabled={busy} onClick={() => demoGo('admin')}>
                  <ShieldCheck size={17} className="text-brand" /><span className="flex-1 text-left">Sign in as demo Admin</span><span className="text-[11px] text-ink-3">full access</span>
                </button>
                <button className="btn h-11 justify-start" disabled={busy} onClick={() => demoGo('manager')}>
                  <UserCog size={17} className="text-lv-orange" /><span className="flex-1 text-left">Sign in as Facility Manager</span><span className="text-[11px] text-ink-3">6 buildings</span>
                </button>
              </div>
            </div>
          )}
          <p className="mt-6 text-[11px] leading-relaxed text-ink-3">Your session ends when you close this tab or after {demo?.session_hours ?? 8} hours.</p>
        </div>
      </div>
    </div>
  )
}
