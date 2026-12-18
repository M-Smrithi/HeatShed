import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { FlaskConical, Play, Square, TriangleAlert } from 'lucide-react'
import { CartesianGrid, ComposedChart, Legend, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../lib/api'
import { useSim } from '../lib/sim'
import type { ScenarioCompare, ScenarioDef, ScenarioRun } from '../lib/types'
import { c1, fmtDayTime, fmtTime } from '../lib/format'
import { ErrorBox, Loading, Note, PageHeader, Panel } from '../components/ui'
import { Confirm, useToast } from '../components/overlay'

const DURATIONS = [24, 48, 72, 120, 168]
const STEPS = [
  'Pick a scenario and press Start. Weather after the current plant-clock time changes; earlier history stays as it was.',
  'Press Play or +6 h in the top bar. The normal alert engine reacts to the new readings: nothing is triggered by hand.',
  'Open HeatAlert to acknowledge, assign, escalate and resolve. Check the notification bell.',
  'Compare scenario vs. baseline below, then Stop (future goes back to normal) or Reset the demo.',
]

export default function Scenarios() {
  const { refresh, sim, version } = useSim()
  const toast = useToast()
  const [data, setData] = useState<Awaited<ReturnType<typeof api.scenarios>> | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [kind, setKind] = useState('heatwave')
  const [hours, setHours] = useState(120)
  const [custom, setCustom] = useState({ temp_offset_c: '3', dewpoint_offset_c: '0', solar_factor: '1', building_id: '', ach: '', machine_factor: '' })
  const [busy, setBusy] = useState(false)
  const [cmpId, setCmpId] = useState<number | null>(null)
  const [cmp, setCmp] = useState<ScenarioCompare | null>(null)
  const [confirmStop, setConfirmStop] = useState(false)

  const load = useCallback(() => api.scenarios().then((d) => { setData(d); setErr(null) }).catch((e: Error) => setErr(e.message)), [])
  useEffect(() => { void load() }, [load, version])
  useEffect(() => { if (data?.active) setKind(data.active.kind) }, [data?.active])
  const showId = cmpId ?? data?.active?.id ?? data?.runs[0]?.id ?? null
  useEffect(() => { if (showId) api.compareScenario(showId).then(setCmp).catch(() => setCmp(null)); else setCmp(null) }, [showId, version])

  async function start() {
    setBusy(true)
    const body: Record<string, unknown> = { kind, duration_hours: hours }
    if (kind === 'custom') for (const [k, v] of Object.entries(custom)) if (v !== '') body[k] = k === 'building_id' ? v : Number(v)
    if (kind === 'high_risk_building' && custom.building_id) body.building_id = custom.building_id
    try { const r = await api.startScenario(body); toast('ok', `Scenario #${r.id} started (SIMULATED).`); setCmpId(null); await refresh(); await load() }
    catch (e) { toast('error', (e as Error).message) }
    setBusy(false)
  }
  async function stop() {
    setBusy(true)
    try { await api.stopScenario(); toast('ok', 'Scenario stopped. The future is back to the baseline.'); await refresh(); await load() }
    catch (e) { toast('error', (e as Error).message) }
    setBusy(false)
  }

  if (err) return <ErrorBox message={err} />
  if (!data) return <Loading />
  const active = data.active
  const def = data.scenarios.find((s) => s.id === kind) as ScenarioDef
  return (
    <div className="space-y-4">
      <PageHeader title="Demo scenario controller" subtitle={<>Run a SIMULATED situation on the fictional estate to show how HeatShed responds. Admin only. {data.label}</>} />
      {active && (
        <div className="flex flex-wrap items-center gap-3 rounded-xl border border-lv-orange/40 bg-lv-orange/10 px-4 py-3 text-sm">
          <TriangleAlert size={18} className="text-lv-orange" />
          <span><b>Scenario #{active.id}: {active.label}</b> is running, {fmtDayTime(active.start_sim_ts)} to {fmtDayTime(active.end_sim_ts)}. Started by {active.started_by}.</span>
          <button className="btn ml-auto" disabled={busy} onClick={() => setConfirmStop(true)}><Square size={14} />Stop scenario</button>
        </div>
      )}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1fr)_380px]">
        <Panel title="Choose a scenario" icon={<FlaskConical size={16} />}>
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {data.scenarios.map((s) => (
              <button key={s.id} disabled={!!active} onClick={() => setKind(s.id)}
                className={`rounded-xl border p-3 text-left transition-colors disabled:opacity-50 ${kind === s.id ? 'border-brand bg-brand/10' : 'border-line hover:border-line-2 hover:bg-white/[0.03]'}`}>
                <div className="text-sm font-semibold">{s.label}</div>
                <div className="mt-1 text-xs text-ink-2">{s.summary}</div>
              </button>
            ))}
          </div>
          <div className="mt-4 rounded-xl bg-white/[0.03] p-3 text-sm"><span className="text-ink-3">What to watch: </span>{def.what_to_watch}</div>
          <div className="mt-4 flex flex-wrap items-end gap-3">
            {kind !== 'normal' && (
              <label className="text-sm"><span className="mb-1 block text-xs text-ink-2">Duration</span>
                <select id="sc-duration" className="field" value={hours} onChange={(e) => setHours(Number(e.target.value))} disabled={!!active}>
                  {DURATIONS.map((h) => <option key={h} value={h}>{h < 48 ? `${h} hours` : `${h / 24} days`}</option>)}</select></label>
            )}
            {(kind === 'high_risk_building' || kind === 'custom') && (
              <label className="text-sm"><span className="mb-1 block text-xs text-ink-2">Building with equipment problem</span>
                <input id="sc-building" className="field w-28" placeholder="B-12" value={custom.building_id} onChange={(e) => setCustom({ ...custom, building_id: e.target.value.toUpperCase() })} disabled={!!active} /></label>
            )}
            {kind === 'custom' && ([
              ['temp_offset_c', 'Air temperature change (°C, −3 to 8)', '0.5'], ['dewpoint_offset_c', 'Dew point change (°C, −3 to 3)', '0.5'],
              ['solar_factor', 'Sunlight factor (0.5 to 1.3)', '0.05'], ['ach', 'Ventilation in that building (air changes/h)', '0.5'],
              ['machine_factor', 'Machine heat factor in that building (0.5 to 2)', '0.1'],
            ] as const).map(([k, l, step]) => (
              <label key={k} className="text-sm"><span className="mb-1 block text-xs text-ink-2">{l}</span>
                <input id={`sc-${k}`} className="field w-36" type="number" step={step} value={custom[k]} onChange={(e) => setCustom({ ...custom, [k]: e.target.value })} disabled={!!active} /></label>
            ))}
            <button className="btn btn-primary" disabled={busy || !!active} onClick={() => void start()}><Play size={15} />{busy ? 'Simulating…' : 'Start scenario'}</button>
          </div>
          <p className="mt-3 text-xs text-ink-3">Starts at the plant clock ({sim ? fmtDayTime(sim.cursor_ts) : '–'}). Re-running the thermal model for every building takes a few seconds.</p>
        </Panel>
        <Panel title="Guided demo">
          <ol className="space-y-3 text-sm">
            {STEPS.map((s, i) => (
              <li key={i} className="flex gap-3"><span className="num flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-brand/15 text-xs font-semibold text-hi">{i + 1}</span><span className="text-ink-2">{s}</span></li>
            ))}
          </ol>
          <div className="mt-4 flex flex-wrap gap-2"><Link className="btn" to="/heatalert?status=open">Open HeatAlert</Link><Link className="btn" to="/">Overview</Link></div>
          <div className="mt-4"><Note>Scenarios never touch the KINFRA real-data layers. Every reading written while a scenario runs is labelled “SIMULATED scenario #N”.</Note></div>
        </Panel>
      </div>

      <Panel title={cmp?.available ? `Scenario vs. baseline · #${cmp.run_id} ${cmp.label}` : 'Scenario vs. baseline'}
        actions={data.runs.length > 0 && (
          <select className="field h-8 text-xs" value={showId ?? ''} onChange={(e) => setCmpId(Number(e.target.value))} aria-label="Scenario run">
            {data.runs.map((r: ScenarioRun) => <option key={r.id} value={r.id}>#{r.id} {r.label} · {r.status}</option>)}</select>)}>
        {!cmp && <p className="text-sm text-ink-3">Start a scenario to compare it with the baseline.</p>}
        {cmp && !cmp.available && <p className="text-sm text-ink-3">{cmp.reason}</p>}
        {cmp?.available && cmp.hourly && cmp.buildings && (
          <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
            <div>
              <div className="mb-1 text-xs text-ink-2">Estate mean WBGT estimate (°C) and outdoor air, {fmtDayTime(cmp.window![0])} to {fmtDayTime(cmp.window![1])}</div>
              <ResponsiveContainer width="100%" height={280}>
                <ComposedChart data={cmp.hourly} margin={{ top: 8, right: 12, bottom: 0, left: -12 }}>
                  <CartesianGrid stroke="#262a31" vertical={false} />
                  <XAxis dataKey="ts" tickFormatter={(t: string) => (t.endsWith('00:00') ? fmtDayTime(t).replace(' 00:00', '') : fmtTime(t))} minTickGap={30} stroke="#70757E" fontSize={11} tickLine={false} />
                  <YAxis unit="°" domain={['dataMin - 1', 'dataMax + 1']} tickFormatter={(v: number) => v.toFixed(0)} stroke="#70757E" fontSize={11} tickLine={false} />
                  <Tooltip contentStyle={{ background: '#202329', border: '1px solid #3a3e46', borderRadius: 10, fontSize: 12 }} labelFormatter={(l) => fmtDayTime(String(l))} formatter={(v) => `${Number(v).toFixed(1)} °C`} />
                  <Legend wrapperStyle={{ fontSize: 12 }} iconType="plainline" />
                  <Line isAnimationActive={false} dataKey="baseline_wbgt_mean" name="Baseline WBGT est" stroke="#A9ADB5" dot={false} strokeWidth={1.6} />
                  <Line isAnimationActive={false} dataKey="scenario_wbgt_mean" name="Scenario WBGT est" stroke="#FF5252" dot={false} strokeWidth={2.2} />
                  <Line isAnimationActive={false} dataKey="scenario_t_out" name="Scenario outdoor air" stroke="#FF8A3D" dot={false} strokeDasharray="4 3" strokeWidth={1.2} />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
            <div className="max-h-[300px] overflow-auto">
              <table className="w-full text-sm">
                <thead className="sticky top-0 bg-card"><tr className="text-left text-xs text-ink-3">
                  <th className="py-1.5 pr-2 font-normal">Building</th><th className="px-2 font-normal">Peak WBGT est</th><th className="px-2 font-normal">Hours High+</th><th className="px-2 font-normal">Hours Critical</th></tr></thead>
                <tbody>
                  {[...cmp.buildings].sort((a, b) => (b.scenario.hours_high_or_worse - b.baseline.hours_high_or_worse) - (a.scenario.hours_high_or_worse - a.baseline.hours_high_or_worse)).map((b) => (
                    <tr key={b.building_id} className="border-t border-line">
                      <td className="py-1.5 pr-2 font-medium">{b.building_id}</td>
                      <td className="num px-2">{c1(b.baseline.peak_wbgt)} → <span className="text-hi">{c1(b.scenario.peak_wbgt)}</span></td>
                      <td className="num px-2">{b.baseline.hours_high_or_worse} → <span className="text-hi">{b.scenario.hours_high_or_worse}</span></td>
                      <td className="num px-2">{b.baseline.hours_critical} → <span className="text-hi">{b.scenario.hours_critical}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="mt-2 text-[11px] text-ink-3">{cmp.note}</p>
            </div>
          </div>
        )}
      </Panel>
      {confirmStop && <Confirm title="Stop the scenario?" confirmLabel="Stop" message="Weather and readings after the current plant-clock time go back to the baseline. What already happened stays in the history, labelled as simulated."
        onCancel={() => setConfirmStop(false)} onConfirm={() => { setConfirmStop(false); void stop() }} />}
    </div>
  )
}
