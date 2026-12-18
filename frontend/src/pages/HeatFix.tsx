import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight, BookmarkPlus, FlaskConical, IndianRupee, Wrench } from 'lucide-react'
import { CartesianGrid, ComposedChart, Legend, Line, ReferenceArea, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../lib/api'
import { useSim } from '../lib/sim'
import { fixLink, useApplicableMeasures, useFixParams } from '../lib/fixparams'
import type { FixOption, FixPlan, FixResult } from '../lib/types'
import { fmtDayTime, fmtTime, inrShort, levelInfo } from '../lib/format'
import { MeasurePicker } from '../components/MeasurePicker'
import { DataChip, ErrorBox, Loading, Note, PageHeader, Panel } from '../components/ui'
import { Modal, useToast } from '../components/overlay'

const axis = { stroke: '#70757E', fontSize: 11, tickLine: false, axisLine: { stroke: '#2b2f36' } }
const tip = { contentStyle: { background: '#202329', border: '1px solid #3a3e46', borderRadius: 10, fontSize: 12 }, labelStyle: { color: '#A9ADB5' } }
const tick = (ts: string) => (ts.endsWith('00:00') ? fmtDayTime(ts).replace(' 00:00', '') : fmtTime(ts))

function Delta({ before, after, unit, digits = 1, better = 'down' }: { before: number; after: number; unit: string; digits?: number; better?: 'down' | 'up' }) {
  const d = after - before
  const good = better === 'down' ? d < 0 : d > 0
  return (
    <div>
      <div className="num text-xl font-semibold">{before.toFixed(digits)} <span className="text-ink-3">→</span> <span className={good ? 'text-lv-green' : d === 0 ? '' : 'text-lv-red'}>{after.toFixed(digits)}</span><span className="text-sm font-normal text-ink-2"> {unit}</span></div>
      <div className={`num text-xs ${good ? 'text-lv-green' : 'text-ink-3'}`}>{d > 0 ? '+' : ''}{d.toFixed(digits)} {unit}</div>
    </div>
  )
}

export default function HeatFix() {
  const { buildings } = useSim()
  const { building, measures, setBuilding, setMeasures } = useFixParams()
  const toast = useToast()
  const [opts, setOpts] = useState<FixOption[] | null>(null)
  const fit = useApplicableMeasures(opts, measures, setMeasures)
  const [res, setRes] = useState<FixResult | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [plans, setPlans] = useState<FixPlan[]>([])
  const [saving, setSaving] = useState(false)
  const b = buildings.find((x) => x.id === building)

  useEffect(() => {
    setOpts(null)
    api.fixOptions(building).then((r) => setOpts(r.options)).catch((e: Error) => setErr(e.message))
    api.plans(building).then(setPlans).catch(() => setPlans([]))
  }, [building])
  useEffect(() => {
    if (!fit.ready) return
    if (!measures.length) { setRes(null); return }
    setBusy(true)
    const t = setTimeout(() => {
      api.fixSimulate(building, measures).then((r) => { setRes(r); setErr(null) }).catch((e: Error) => { setRes(null); setErr(e.message) }).finally(() => setBusy(false))
    }, 250)
    return () => clearTimeout(t)
  }, [building, fit.ready, measures.join(',')]) // eslint-disable-line react-hooks/exhaustive-deps

  const th = res?.baseline.thresholds
  return (
    <div className="space-y-4">
      <PageHeader title="HeatFix" subtitle="Test cooling measures on a building before spending money. The same thermal model that produces the readings is re-run with the changed roof, ventilation or machine heat."
        actions={<label className="flex items-center gap-2 text-sm text-ink-2"><span className="hidden sm:inline">Building</span>
          <select id="fix-building" className="field min-w-[15rem]" value={building} onChange={(e) => setBuilding(e.target.value)}>
            {buildings.map((x) => <option key={x.id} value={x.id}>{x.name} · {levelInfo(x.current.level).label}</option>)}</select></label>} />
      {err && <ErrorBox message={err} />}
      {fit.note && <div className="rounded-lg border border-line bg-card-2 px-3 py-2 text-sm text-ink-2">{fit.note} <button className="ml-1 text-hi hover:underline" onClick={fit.clearNote}>Dismiss</button></div>}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[400px_minmax(0,1fr)]">
        <div className="space-y-4">
          <Panel title="Measures" icon={<Wrench size={16} />} actions={measures.length > 0 && <button className="text-xs text-hi hover:underline" onClick={() => setMeasures([])}>Clear</button>}>
            {b && <p className="mb-3 text-xs text-ink-2">{b.roof_label} · {b.ach} air changes/h · {b.machine_w_m2} W/m² machines · {b.workers} workers ({b.workload_class})</p>}
            {!opts ? <Loading /> : <MeasurePicker options={opts} value={measures} onChange={setMeasures} />}
            <div className="mt-3"><Note>Costs are HeatShed planning estimates (low–high range), not quotes. Measures in the same family (for example insulation or radiant barrier) replace each other.</Note></div>
          </Panel>
          {plans.length > 0 && (
            <Panel title={`Saved plans for ${building} (${plans.length})`} bodyClass="p-2">
              <ul className="space-y-1">{plans.map((p) => (
                <li key={p.id}><Link to={fixLink('heatfix', p.building_id, p.measures)} className="block rounded-lg px-2.5 py-2 text-sm hover:bg-white/5">
                  <div className="flex justify-between gap-2"><span className="font-medium">{p.name}</span><span className="num text-xs text-ink-2">{inrShort(p.summary.capex)}</span></div>
                  <div className="text-xs text-ink-3">{p.measure_labels.join(' + ')} · by {p.created_by}{p.status === 'in_action' ? ' · work order created' : ''}</div></Link>
                  <Link className="ml-2.5 text-[11px] text-hi hover:underline" to={`/heataction?new=1&building=${p.building_id}&plan=${p.id}`}>Create work order →</Link></li>))}</ul>
            </Panel>
          )}
        </div>

        <div className="space-y-4">
          {!measures.length && (
            <Panel title="Pick one or more measures" icon={<FlaskConical size={16} />}>
              <p className="text-sm text-ink-2">The estimate appears here at once: shift-average heat stress, peak temperatures and how many worker-hours fall into High or Critical heat, before and after.</p>
              <p className="mt-2 text-sm text-ink-2">Not sure where to start? <Link to={`/heatdiagnose`} className="text-hi hover:underline">HeatDiagnose</Link> shows the likely causes, and the <Link to="/budget" className="text-hi hover:underline">Budget Optimiser</Link> picks packages across the estate.</p>
            </Panel>
          )}
          {measures.length > 0 && !res && busy && <Panel><Loading label="Running the thermal model…" /></Panel>}
          {res && th && (
            <>
              <Panel title={`${res.building_name}: ${res.measure_labels.join(' + ')}`} actions={<div className="flex items-center gap-1.5"><DataChip kind="simulated" /><DataChip kind="estimate" />{busy && <span className="text-xs text-ink-3">updating…</span>}</div>}>
                <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
                  <div><div className="mb-1 text-xs text-ink-3">Shift-average WBGT est</div><Delta before={res.baseline.shift_mean_wbgt} after={res.with_fix.shift_mean_wbgt} unit="°C" /></div>
                  <div><div className="mb-1 text-xs text-ink-3">Peak indoor air</div><Delta before={res.baseline.peak_t_in} after={res.with_fix.peak_t_in} unit="°C" /></div>
                  <div><div className="mb-1 text-xs text-ink-3">Shift hours at High or worse</div><Delta before={res.baseline.shift_hours_high_or_worse} after={res.with_fix.shift_hours_high_or_worse} unit="h" digits={0} /></div>
                  <div><div className="mb-1 text-xs text-ink-3">Worker-hours at High or worse</div><Delta before={res.baseline.worker_hours_high_or_worse} after={res.with_fix.worker_hours_high_or_worse} unit="" digits={0} /></div>
                </div>
                <p className="mt-3 text-xs text-ink-3">Reference: {res.reference_period}. Shift hours = Mon–Sat 08:00–17:00 ({res.baseline.shift_hours} h). Critical hours {res.baseline.shift_hours_critical} → {res.with_fix.shift_hours_critical}.</p>
                <div className="mt-4 flex flex-wrap gap-2">
                  <Link className="btn btn-primary" to={fixLink('heatroi', building, measures)}><IndianRupee size={15} />Costs and payback<ArrowRight size={14} /></Link>
                  <button className="btn" onClick={() => setSaving(true)}><BookmarkPlus size={15} />Save as plan</button>
                </div>
              </Panel>
              <Panel title="Heatwave days, before and after (WBGT estimate)">
                <ResponsiveContainer width="100%" height={260}>
                  <ComposedChart data={res.series} margin={{ top: 8, right: 12, bottom: 0, left: -12 }}>
                    <ReferenceArea y1={th.orange} y2={th.red} fill="#FF8A3D" fillOpacity={0.08} ifOverflow="hidden" />
                    <ReferenceArea y1={th.red} y2={60} fill="#FF4D4D" fillOpacity={0.09} ifOverflow="hidden" />
                    <CartesianGrid stroke="#262a31" vertical={false} />
                    <XAxis dataKey="ts" tickFormatter={tick} minTickGap={30} {...axis} />
                    <YAxis unit="°" domain={['dataMin - 1', 'dataMax + 1']} tickFormatter={(v: number) => v.toFixed(0)} {...axis} />
                    <Tooltip {...tip} labelFormatter={(l) => fmtDayTime(String(l))} formatter={(v) => `${Number(v).toFixed(1)} °C`} />
                    <Legend wrapperStyle={{ fontSize: 12 }} iconType="plainline" />
                    <Line isAnimationActive={false} dataKey="base_wbgt" name="Now" stroke="#A9ADB5" strokeWidth={1.6} dot={false} />
                    <Line isAnimationActive={false} dataKey="fix_wbgt" name="With the measures" stroke="#3DBE7A" strokeWidth={2.2} dot={false} />
                  </ComposedChart>
                </ResponsiveContainer>
                <p className="text-xs text-ink-3">Shaded: High (orange) and Critical (red) bands for {b?.workload_class} work, demo thresholds.</p>
              </Panel>
              <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                <Panel title="Indoor air and roof surface">
                  <ResponsiveContainer width="100%" height={220}>
                    <ComposedChart data={res.series} margin={{ top: 8, right: 12, bottom: 0, left: -12 }}>
                      <CartesianGrid stroke="#262a31" vertical={false} />
                      <XAxis dataKey="ts" tickFormatter={tick} minTickGap={36} {...axis} />
                      <YAxis unit="°" tickFormatter={(v: number) => v.toFixed(0)} {...axis} />
                      <Tooltip {...tip} labelFormatter={(l) => fmtDayTime(String(l))} formatter={(v) => `${Number(v).toFixed(1)} °C`} />
                      <Legend wrapperStyle={{ fontSize: 11 }} iconType="plainline" />
                      <Line isAnimationActive={false} dataKey="base_t_in" name="Indoor now" stroke="#FF5252" dot={false} strokeWidth={1.4} />
                      <Line isAnimationActive={false} dataKey="fix_t_in" name="Indoor after" stroke="#3DBE7A" dot={false} strokeWidth={2} />
                      <Line isAnimationActive={false} dataKey="base_roof" name="Roof now" stroke="#B71C1C" dot={false} strokeDasharray="4 3" strokeWidth={1} />
                      <Line isAnimationActive={false} dataKey="fix_roof" name="Roof after" stroke="#81C784" dot={false} strokeDasharray="4 3" strokeWidth={1} />
                      <Line isAnimationActive={false} dataKey="t_out" name="Outdoor" stroke="#70757E" dot={false} strokeWidth={1} />
                    </ComposedChart>
                  </ResponsiveContainer>
                </Panel>
                <Panel title="What each measure contributes">
                  {res.singles.length === 0 ? <p className="text-sm text-ink-2">Add a second measure to see how measures overlap.</p> : (
                    <ul className="space-y-2.5">
                      {res.singles.map((s) => {
                        const max = Math.max(...res.singles.map((x) => x.shift_mean_wbgt_drop), res.baseline.shift_mean_wbgt - res.with_fix.shift_mean_wbgt, 0.01)
                        return (
                          <li key={s.id} className="text-sm">
                            <div className="flex justify-between gap-2"><span>{s.label} alone</span><span className="num text-ink-2">−{s.shift_mean_wbgt_drop.toFixed(2)} °C</span></div>
                            <div className="mt-1 h-2 rounded bg-white/5"><div className="h-2 rounded bg-ink-3" style={{ width: `${(100 * s.shift_mean_wbgt_drop) / max}%` }} /></div>
                          </li>
                        )
                      })}
                      <li className="text-sm font-medium">
                        <div className="flex justify-between gap-2"><span>All together</span><span className="num text-lv-green">−{(res.baseline.shift_mean_wbgt - res.with_fix.shift_mean_wbgt).toFixed(2)} °C</span></div>
                        <div className="mt-1 h-2 rounded bg-white/5"><div className="h-2 rounded bg-lv-green" style={{ width: `${(100 * (res.baseline.shift_mean_wbgt - res.with_fix.shift_mean_wbgt)) / Math.max(...res.singles.map((x) => x.shift_mean_wbgt_drop), res.baseline.shift_mean_wbgt - res.with_fix.shift_mean_wbgt, 0.01)}%` }} /></div>
                      </li>
                    </ul>
                  )}
                  <div className="mt-3 space-y-2">{res.notes.map((n) => <Note key={n}>{n}</Note>)}</div>
                </Panel>
              </div>
              <p className="text-center text-[11px] text-ink-3">{res.caveat}</p>
            </>
          )}
        </div>
      </div>
      {saving && res && <SavePlan building={building} measures={measures} source="heatfix" onClose={() => setSaving(false)}
        onSaved={(p) => { setSaving(false); setPlans((x) => [p, ...x]); toast('ok', `Plan “${p.name}” saved.`) }} defaultName={`${building}: ${res.measure_labels.join(' + ')}`} />}
    </div>
  )
}

export function SavePlan({ building, measures, source, defaultName, budgetRunId, onClose, onSaved }: {
  building: string; measures: string[]; source: string; defaultName: string; budgetRunId?: number; onClose: () => void; onSaved: (p: FixPlan) => void
}) {
  const [name, setName] = useState(defaultName.slice(0, 100))
  const [notes, setNotes] = useState('')
  const [busy, setBusy] = useState(false)
  const toast = useToast()
  return (
    <Modal title="Save as plan" onClose={onClose} width="max-w-md">
      <form className="space-y-3 text-sm" onSubmit={async (e) => {
        e.preventDefault(); setBusy(true)
        try { onSaved(await api.savePlan({ name, building_id: building, measures, source, budget_run_id: budgetRunId, notes: notes || undefined })) }
        catch (er) { toast('error', (er as Error).message) }
        setBusy(false)
      }}>
        <label className="block"><span className="mb-1 block text-ink-2">Plan name</span><input id="plan-name" className="field w-full" required minLength={3} maxLength={100} value={name} onChange={(e) => setName(e.target.value)} /></label>
        <label className="block"><span className="mb-1 block text-ink-2">Notes (optional)</span><textarea className="field h-20 w-full py-2" maxLength={1000} value={notes} onChange={(e) => setNotes(e.target.value)} /></label>
        <p className="text-xs text-ink-3">The plan stores the measures and a snapshot of the simulated results and costs. HeatAction (next milestone) turns saved plans into work orders.</p>
        <div className="flex justify-end gap-2"><button type="button" className="btn" onClick={onClose}>Cancel</button><button className="btn btn-primary" disabled={busy}>Save plan</button></div>
      </form>
    </Modal>
  )
}

