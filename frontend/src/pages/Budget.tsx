import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { BookmarkPlus, Calculator, PiggyBank, Wrench } from 'lucide-react'
import { CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Scatter, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { useSim } from '../lib/sim'
import { fixLink } from '../lib/fixparams'
import type { BudgetResult } from '../lib/types'
import { inrShort, levelInfo } from '../lib/format'
import { DataChip, ErrorBox, Loading, Note, PageHeader, Panel } from '../components/ui'
import { useToast } from '../components/overlay'

const OBJ: Record<string, string> = {
  exposure: 'Take the most worker-hours out of High-or-worse heat',
  high_risk_first: 'Worst buildings first',
  npv: 'Highest net present value',
}

export default function Budget() {
  const { buildings } = useSim()
  const { isAdmin } = useAuth()
  const toast = useToast()
  const [lakh, setLakh] = useState('20')
  const [objective, setObjective] = useState('exposure')
  const [maxM, setMaxM] = useState(2)
  const [scope, setScope] = useState<string[]>([])
  const [res, setRes] = useState<BudgetResult | null>(null)
  const [runs, setRuns] = useState<Awaited<ReturnType<typeof api.budgetRuns>>>([])
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [saved, setSaved] = useState<Set<string>>(new Set())
  const [savingAll, setSavingAll] = useState(false)

  useEffect(() => { setScope(buildings.map((b) => b.id)) }, [buildings.length]) // eslint-disable-line react-hooks/exhaustive-deps
  const loadRuns = () => api.budgetRuns().then(setRuns).catch(() => setRuns([]))
  useEffect(() => { void loadRuns() }, [])

  async function run() {
    setBusy(true); setErr(null)
    try {
      const r = await api.optimise({ budget_inr: Number(lakh) * 1e5, objective, max_measures: maxM, building_ids: scope })
      setRes(r); setSaved(new Set()); void loadRuns()
    } catch (e) { setErr((e as Error).message) }
    setBusy(false)
  }
  async function saveAll() {
    if (!res) return
    setSavingAll(true)
    const todo = res.selected.filter((p) => !saved.has(p.building_id))
    const out = await Promise.allSettled(todo.map((p) => api.savePlan({ name: `${p.building_id}: ${p.labels.join(' + ')} (budget run #${res.run_id})`,
      building_id: p.building_id, measures: p.measures, source: 'budget', budget_run_id: res.run_id })))
    const ok = todo.filter((_, i) => out[i].status === 'fulfilled').map((p) => p.building_id)
    setSaved((s) => new Set([...s, ...ok]))
    const bad = out.find((r) => r.status === 'rejected') as PromiseRejectedResult | undefined
    if (bad) toast('error', (bad.reason as Error).message)
    toast('ok', `${ok.length} plans saved for HeatAction.`)
    setSavingAll(false)
  }

  const gain = res && res.greedy.totals.objective_value > 0 ? (100 * (res.totals.objective_value - res.greedy.totals.objective_value)) / res.greedy.totals.objective_value : null
  return (
    <div className="space-y-4">
      <PageHeader title="Budget Optimiser" subtitle={<>Best set of fixes across {isAdmin ? 'the estate' : 'your buildings'} for a fixed budget. Every building's options are simulated, then OR-Tools CP-SAT picks the combination exactly. It is a real optimisation, not a sorted list.</>} />
      {err && <ErrorBox message={err} />}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[340px_minmax(0,1fr)]">
        <Panel title="Set up" icon={<Calculator size={16} />}>
          <div className="space-y-3 text-sm">
            <label className="block"><span className="mb-1 block text-ink-2">Budget (₹ lakh)</span>
              <input id="budget-lakh" className="field num w-full" type="number" min={0.1} max={1000} step={0.5} value={lakh} onChange={(e) => setLakh(e.target.value)} /></label>
            <label className="block"><span className="mb-1 block text-ink-2">Goal</span>
              <select id="budget-objective" className="field w-full" value={objective} onChange={(e) => setObjective(e.target.value)}>
                {Object.entries(OBJ).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
            <label className="block"><span className="mb-1 block text-ink-2">Measures per building, at most</span>
              <select className="field w-full" value={maxM} onChange={(e) => setMaxM(Number(e.target.value))}>
                {[1, 2, 3].map((n) => <option key={n} value={n}>{n}</option>)}</select></label>
            <fieldset><legend className="mb-1 flex w-full justify-between text-ink-2"><span>Buildings ({scope.length})</span>
              <span className="space-x-2 text-xs"><button type="button" className="text-hi hover:underline" onClick={() => setScope(buildings.map((b) => b.id))}>All</button>
                <button type="button" className="text-hi hover:underline" onClick={() => setScope(buildings.filter((b) => b.current.level >= 2).map((b) => b.id))}>Hot now</button></span></legend>
              <div className="grid max-h-48 grid-cols-3 gap-1 overflow-auto">
                {buildings.map((b) => (
                  <label key={b.id} className={`flex items-center gap-1.5 rounded-md border px-2 py-1 text-xs ${scope.includes(b.id) ? 'border-brand/50 bg-brand/10' : 'border-line'}`}>
                    <input type="checkbox" className="accent-[#E53935]" checked={scope.includes(b.id)} onChange={(e) => setScope(e.target.checked ? [...scope, b.id] : scope.filter((x) => x !== b.id))} />
                    <span>{b.id}</span><span className="ml-auto h-1.5 w-1.5 rounded-full" style={{ background: levelInfo(b.current.level).color }} />
                  </label>))}
              </div></fieldset>
            <button className="btn btn-primary w-full justify-center" disabled={busy || !scope.length || !(Number(lakh) > 0)} onClick={() => void run()}>
              <PiggyBank size={15} />{busy ? 'Simulating every option…' : 'Optimise'}</button>
            <p className="text-xs text-ink-3">Takes a few seconds: every applicable package of up to {maxM} measures is simulated for each building.</p>
            {runs.length > 0 && (
              <label className="block border-t border-line pt-3"><span className="mb-1 block text-ink-2">Earlier runs</span>
                <select className="field w-full text-xs" value="" onChange={(e) => e.target.value && api.budgetRun(Number(e.target.value)).then((r) => { setRes(r); setSaved(new Set()) }).catch((er: Error) => setErr(er.message))}>
                  <option value="">Open an earlier run…</option>
                  {runs.map((r) => <option key={r.id} value={r.id}>#{r.id} · {inrShort(r.budget)} · {OBJ[r.objective] ?? r.objective} · {r.building_ids.length} bldg</option>)}</select></label>
            )}
          </div>
        </Panel>

        <div className="space-y-4">
          {!res && !busy && <Panel title="How it works"><ul className="list-disc space-y-1.5 pl-5 text-sm text-ink-2">
            <li>For each building, HeatShed simulates every allowed package (cool roof, insulation, fans, coolers, solar canopy and so on, up to {maxM} together) on the reference hot month.</li>
            <li>Each package gets a cost (central estimate), its effect on worker-hours in High-or-worse heat, and its NPV from HeatROI.</li>
            <li>The solver picks at most one package per building so that the goal is as large as possible without going over budget.</li>
            <li>You also see what a simple "best value per rupee first" list would have chosen, and how the result changes with the budget.</li>
          </ul></Panel>}
          {busy && <Panel><Loading label="Simulating every option and solving…" /></Panel>}
          {res && !busy && (
            <>
              <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
                <Card label="Spent" value={inrShort(res.totals.capex)} sub={`of ${inrShort(res.budget)} budget`} />
                <Card label="Worker-hours out of High heat / year" value={res.totals.worker_hours_avoided.toLocaleString('en-IN')} sub={`${res.totals.buildings} buildings treated`} />
                <Card label="Total NPV (central)" value={inrShort(res.totals.npv)} sub="productivity range in HeatROI" />
                <Card label="vs simple ranked list" value={gain == null ? '–' : `${gain >= 0 ? '+' : ''}${gain.toFixed(0)}%`} sub={`same goal, same budget (list: ${Math.round(res.greedy.totals.objective_value).toLocaleString('en-IN')})`} accent={gain != null && gain > 0} />
              </div>
              <Panel title={`Chosen packages · ${res.objective_label}`} icon={<Wrench size={16} />} bodyClass="p-0"
                actions={<div className="flex items-center gap-2"><DataChip kind="estimate" /><button className="btn h-8 text-xs" disabled={savingAll || !res.selected.length || saved.size === res.selected.length} onClick={() => void saveAll()}><BookmarkPlus size={13} />{savingAll ? 'Saving…' : 'Save all as plans'}</button></div>}>
                {res.selected.length === 0 && <p className="p-4 text-sm text-ink-2">Nothing fits. Raise the budget or include more buildings.</p>}
                <ul className="divide-y divide-line">
                  {res.selected.map((p) => (
                    <li key={p.building_id} className="grid gap-3 px-4 py-3 md:grid-cols-[minmax(0,1fr)_auto]">
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-baseline gap-x-2"><span className="font-semibold">{p.building_id}</span><span className="text-sm">{p.labels.join(' + ')}</span>
                          {saved.has(p.building_id) && <span className="text-[11px] text-lv-green">saved</span>}</div>
                        <ul className="mt-1 space-y-0.5 text-xs text-ink-2">{p.why.map((w) => <li key={w}>• {w}</li>)}</ul>
                      </div>
                      <div className="flex items-start gap-4 text-right text-sm md:flex-col md:items-end md:gap-1">
                        <span className="num font-semibold">{inrShort(p.capex)}</span>
                        <span className="num text-xs text-ink-2">−{p.shift_mean_wbgt_drop.toFixed(1)} °C shift WBGT · {p.worker_hours_avoided.toLocaleString('en-IN')} wh/yr</span>
                        <span className="flex gap-2 text-xs"><Link className="text-hi hover:underline" to={fixLink('heatfix', p.building_id, p.measures)}>HeatFix</Link><Link className="text-hi hover:underline" to={fixLink('heatroi', p.building_id, p.measures)}>HeatROI</Link></span>
                      </div>
                    </li>
                  ))}
                </ul>
                {res.skipped.length > 0 && <p className="border-t border-line px-4 py-2.5 text-xs text-ink-3">Not funded: {res.skipped.map((s) => `${s.building_id} (${s.reason.toLowerCase()})`).join(', ')}.</p>}
              </Panel>
              <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                <Panel title="What a bigger or smaller budget buys">
                  <ResponsiveContainer width="100%" height={230}>
                    <ComposedChart data={res.frontier} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
                      <CartesianGrid stroke="#262a31" vertical={false} />
                      <XAxis dataKey="budget" stroke="#70757E" fontSize={11} tickLine={false} tickFormatter={(v: number) => inrShort(v)} />
                      <YAxis stroke="#70757E" fontSize={11} tickLine={false} width={60} tickFormatter={(v: number) => (objective === 'npv' ? inrShort(v) : v >= 1000 ? `${(v / 1000).toFixed(0)}k` : String(v))} />
                      <Tooltip contentStyle={{ background: '#202329', border: '1px solid #3a3e46', borderRadius: 10, fontSize: 12 }}
                        labelFormatter={(l) => `Budget ${inrShort(Number(l))}`} formatter={(v) => (objective === 'npv' ? inrShort(Number(v)) : Math.round(Number(v)).toLocaleString('en-IN'))} />
                      <ReferenceLine x={res.budget} stroke="#E53935" strokeDasharray="4 3" />
                      <Line isAnimationActive={false} dataKey="objective_value" name="Goal achieved" stroke="#FF5252" strokeWidth={2.2} />
                      <Scatter isAnimationActive={false} dataKey="objective_value" fill="#FF5252" />
                    </ComposedChart>
                  </ResponsiveContainer>
                  <p className="text-xs text-ink-3">Each point is re-optimised at 25% to 200% of your budget. The dashed line is your budget.</p>
                </Panel>
                <Panel title="Compared with a simple ranked list">
                  <p className="text-sm text-ink-2">Ranking packages by value per rupee and taking them in order until the money runs out would choose:</p>
                  <ul className="mt-2 max-h-40 space-y-0.5 overflow-auto text-xs text-ink-2">{res.greedy.selected.map((g) => <li key={g.building_id}>{g.building_id}: {g.labels.join(' + ')} · {inrShort(g.capex)}</li>)}</ul>
                  <p className="mt-3 text-sm">Optimiser: <b>{Math.round(res.totals.objective_value).toLocaleString('en-IN')}</b> vs ranked list: <b>{Math.round(res.greedy.totals.objective_value).toLocaleString('en-IN')}</b> ({OBJ[res.objective]?.toLowerCase()}).</p>
                  <div className="mt-3 space-y-1.5">{res.notes.map((n) => <Note key={n}>{n}</Note>)}</div>
                  <p className="mt-2 text-[11px] text-ink-3">{res.solver} · {res.status} · {res.candidates_tested} packages tested · {res.seconds}s · run #{res.run_id}</p>
                </Panel>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  )
}

function Card({ label, value, sub, accent }: { label: string; value: string; sub?: string; accent?: boolean }) {
  return (
    <div className="panel min-w-0 p-4">
      <div className="truncate text-xs text-ink-2">{label}</div>
      <div className={`num mt-2 text-2xl font-semibold ${accent ? 'text-lv-green' : ''}`}>{value}</div>
      {sub && <div className="mt-1 text-xs text-ink-3">{sub}</div>}
    </div>
  )
}
