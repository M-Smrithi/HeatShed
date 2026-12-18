import { useEffect, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { ChevronLeft, ChevronRight, Compass, Play, X } from 'lucide-react'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { useSim } from '../lib/sim'
import { useToast } from './overlay'

type Step = { path: string; title: string; body: string; say?: string; admin?: boolean; action?: { label: string; run: () => Promise<string> } }
const KEY = 'heatshed_tour_step'

export function useTourSteps(): Step[] {
  const { refresh, sim } = useSim()
  const adv = (h: number) => async () => { await api.advance(h); await refresh(); return `Plant clock moved ${h} hours.` }
  return [
    { path: '/', title: '1. The problem, in one screen',
      body: 'A fictional estate of 16 factory sheds in a hot, humid coastal climate. Every number is a simulated estimate from a physics model and is labelled so. Metric cards are clickable.',
      say: 'Tin-roof sheds in Kerala reach dangerous heat stress in the afternoon. Nobody measures it, so nobody acts.',
      action: { label: 'Move to the hot afternoon (+8 h)', run: adv(8) } },
    { path: '/scenarios', title: '2. Make a heatwave happen', admin: true,
      body: 'Admins can run SIMULATED scenarios. The weather changes only from now on, the alert engine reacts on its own, and a striped banner shows on every page.',
      action: { label: 'Start the "Critical heat event" scenario', run: async () => { if (sim) { await api.startScenario({ kind: 'critical', duration_hours: 72 }); await api.advance(4); await refresh() } return 'Scenario started and clock moved 4 hours.' } } },
    { path: '/heatalert?status=open', title: '3. Alerts with a real workflow',
      body: 'Severity from two rules, with persistence so single spikes are ignored. Acknowledge, assign, escalate, resolve and reopen: each step records who, when and why. Notifications are in-app only.' },
    { path: '/heatdiagnose', title: '4. Why is it hot?',
      body: 'Rule-based checks on the readings: sun on the roof, weak ventilation, machine heat, humidity. Each cause shows its evidence and confidence, and links straight to a fix to test.' },
    { path: '/heatfix?building=B-12&m=cool_roof,exhaust_fans', title: '5. Test fixes before spending',
      body: 'The same thermal model re-runs with the changed roof and ventilation. Packages are simulated together, so overlapping effects are not double-counted. Evaporative coolers add humidity, which the model accounts for.' },
    { path: '/heatroi?building=B-12&m=cool_roof,exhaust_fans', title: '6. Is it worth it?',
      body: 'Costs are ranges, productivity uses about 2 % per °C from Indian manufacturing research with a 1–3 % sensitivity range, and the break-even value of a worker-shift is the honest headline.' },
    { path: '/budget', title: '7. Best use of a fixed budget',
      body: 'Every package for every shed is simulated, then OR-Tools CP-SAT picks the best set. It beats a simple ranked list, and the curve shows what more or less money buys. Press Optimise.' },
    { path: '/heataction', title: '8. From decision to done',
      body: 'Plans become work orders with owners and plant-clock due dates. Completing a retrofit updates the digital twin; verification compares the shed with and without the fix. Admins verify; anyone can reopen with a reason.' },
    { path: '/copilot', title: '9. Ask in plain words',
      body: 'The Copilot runs the same tools with your permissions and shows each one it used. Without an API key it says it is in offline mode. It never creates anything without your Confirm.' },
    { path: '/heatscan?site=kinfra', title: '10. The real site: KINFRA Thumba',
      body: 'Real Landsat surface temperature on the provisional KINFRA outline. This scene has no valid pixels over the campus, and the app says so instead of inventing detail. Click the map to inspect a pixel.' },
    { path: '/heatsense?site=kinfra', title: '11. Real weather, honest estimates',
      body: 'Live Open-Meteo weather drives the physics model for a shed you describe. It is labelled as hypothetical, because there is no indoor data from KINFRA buildings. Sensors appear here when installed.' },
    { path: '/reports', title: '12. Take it away',
      body: 'Estate and building PDFs and CSV exports, scoped to the user and recorded in the activity log. That is the end of the tour. Use Reset in the top bar to start the demo again.' },
  ]
}

export function TourButton({ onStart }: { onStart: () => void }) {
  return <button className="btn hidden h-9 px-2.5 lg:inline-flex" onClick={onStart} title="Guided judge tour"><Compass size={15} /><span className="hidden 2xl:inline">Tour</span></button>
}

export function Tour({ step, setStep }: { step: number | null; setStep: (s: number | null) => void }) {
  const { isAdmin } = useAuth()
  const all = useTourSteps()
  const steps = all.filter((s) => isAdmin || !s.admin)
  const nav = useNavigate()
  const loc = useLocation()
  const toast = useToast()
  const [busy, setBusy] = useState(false)
  const s = step != null ? steps[Math.min(step, steps.length - 1)] : null
  useEffect(() => { try { if (step == null) sessionStorage.removeItem(KEY); else sessionStorage.setItem(KEY, String(step)) } catch { /* ignore */ } }, [step])
  useEffect(() => { if (s && loc.pathname + loc.search !== s.path) nav(s.path) }, [step]) // eslint-disable-line react-hooks/exhaustive-deps
  if (!s || step == null) return null
  return (
    <aside className="fixed right-3 bottom-3 z-[1200] w-[min(94vw,380px)] rounded-2xl border border-brand/50 bg-sidebar p-4 shadow-2xl" role="dialog" aria-label="Guided tour">
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-2 text-xs text-hi"><Compass size={14} />Judge tour · {step + 1} of {steps.length}</div>
        <button className="text-ink-3 hover:text-ink" onClick={() => setStep(null)} aria-label="End tour"><X size={16} /></button>
      </div>
      <h2 className="mt-1.5 text-base font-semibold">{s.title}</h2>
      <p className="mt-1 text-sm text-ink-2">{s.body}</p>
      {s.say && <p className="mt-2 border-l-2 border-brand pl-2 text-xs text-ink-2 italic">Say: “{s.say}”</p>}
      {s.action && (
        <button className="btn mt-3 w-full justify-center" disabled={busy} onClick={async () => {
          setBusy(true)
          try { toast('ok', await s.action!.run()) } catch (e) { toast('error', (e as Error).message) }
          setBusy(false)
        }}><Play size={14} />{busy ? 'Working…' : s.action.label}</button>
      )}
      <div className="mt-3 flex items-center justify-between">
        <button className="btn h-8 text-xs" disabled={step === 0} onClick={() => setStep(step - 1)}><ChevronLeft size={14} />Back</button>
        <div className="flex gap-1">{steps.map((_, i) => <span key={i} className={`h-1.5 w-1.5 rounded-full ${i === step ? 'bg-brand' : 'bg-white/15'}`} />)}</div>
        {step < steps.length - 1
          ? <button className="btn btn-primary h-8 text-xs" onClick={() => setStep(step + 1)}>Next<ChevronRight size={14} /></button>
          : <button className="btn btn-primary h-8 text-xs" onClick={() => setStep(null)}>Finish</button>}
      </div>
    </aside>
  )
}

export function initialTourStep(): number | null {
  try { const v = sessionStorage.getItem(KEY); return v == null ? null : Number(v) } catch { return null }
}
