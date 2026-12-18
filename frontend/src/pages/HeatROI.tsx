import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowLeft, BookmarkPlus, IndianRupee, RotateCcw, Save, SlidersHorizontal, Wrench } from 'lucide-react'
import { Bar, CartesianGrid, ComposedChart, Legend, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { useSim } from '../lib/sim'
import { fixLink, useApplicableMeasures, useFixParams } from '../lib/fixparams'
import type { FixOption, RoiAssumptions, RoiResult } from '../lib/types'
import { inr, inrShort, levelInfo } from '../lib/format'
import { MeasurePicker } from '../components/MeasurePicker'
import { DataChip, ErrorBox, Loading, Note, PageHeader, Panel } from '../components/ui'
import { useToast } from '../components/overlay'
import { SavePlan } from './HeatFix'

const LABELS: Record<string, [string, string]> = {
  value_per_worker_shift: ['Value of one worker-shift', '₹'], slope_central_pct: ['Productivity loss, central', '% per °C'],
  slope_low_pct: ['… low case', '% per °C'], slope_high_pct: ['… high case', '% per °C'], t_ref_c: ['Losses start above', '°C indoor'],
  hot_months: ['Hot months per year', 'months'], working_days: ['Working days per year', 'days'], discount_rate_pct: ['Discount rate', '%'],
  horizon_years: ['Years analysed', 'years'], tariff_inr_kwh: ['Electricity tariff', '₹/kWh'], pv_kwh_per_kwp_day: ['Solar yield', 'kWh/kWp/day'],
}

export default function HeatROI() {
  const { buildings } = useSim()
  const { isAdmin } = useAuth()
  const toast = useToast()
  const { building, measures, setBuilding, setMeasures } = useFixParams()
  const [opts, setOpts] = useState<FixOption[] | null>(null)
  const fit = useApplicableMeasures(opts, measures, setMeasures)
  const [meta, setMeta] = useState<RoiAssumptions | null>(null)
  const [draft, setDraft] = useState<Record<string, string>>({})
  const [res, setRes] = useState<RoiResult | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [saving, setSaving] = useState(false)

  useEffect(() => { api.roiAssumptions().then((m) => { setMeta(m); setDraft(Object.fromEntries(Object.entries(m.values).map(([k, v]) => [k, String(v)]))) }).catch((e: Error) => setErr(e.message)) }, [])
  useEffect(() => { setOpts(null); api.fixOptions(building).then((r) => setOpts(r.options)).catch((e: Error) => setErr(e.message)) }, [building])
  const overrides = useMemo(() => {
    if (!meta) return null
    const o: Record<string, number> = {}
    for (const [k, v] of Object.entries(draft)) if (v !== '' && Number(v) !== meta.values[k]) o[k] = Number(v)
    return o
  }, [draft, meta])
  useEffect(() => {
    if (!fit.ready) return
    if (!measures.length || !overrides) { setRes(null); return }
    setBusy(true)
    const t = setTimeout(() => {
      api.roiEvaluate(building, measures, overrides).then((r) => { setRes(r); setErr(null) }).catch((e: Error) => setErr(e.message)).finally(() => setBusy(false))
    }, 350)
    return () => clearTimeout(t)
  }, [building, fit.ready, measures.join(','), JSON.stringify(overrides)]) // eslint-disable-line react-hooks/exhaustive-deps

  const f = res?.finance
  const chart = f ? f.cases.central.cashflows.map((cf, y) => ({
    year: y, flow: cf, cumulative: f.cumulative_discounted_central[y],
    low: f.cases.low.cashflows.slice(0, y + 1).reduce((s, v, t) => s + v / (1 + f.assumptions.discount_rate_pct / 100) ** t, 0),
    high: f.cases.high.cashflows.slice(0, y + 1).reduce((s, v, t) => s + v / (1 + f.assumptions.discount_rate_pct / 100) ** t, 0),
  })) : []

  return (
    <div className="space-y-4">
      <PageHeader title="HeatROI" subtitle="Is a fix worth the money? Costs, electricity and a productivity range from published Indian research, with every assumption editable."
        actions={<label className="flex items-center gap-2 text-sm text-ink-2"><span className="hidden sm:inline">Building</span>
          <select id="roi-building" className="field min-w-[15rem]" value={building} onChange={(e) => setBuilding(e.target.value)}>
            {buildings.map((x) => <option key={x.id} value={x.id}>{x.name} · {levelInfo(x.current.level).label}</option>)}</select></label>} />
      {err && <ErrorBox message={err} />}
      {fit.note && <div className="rounded-lg border border-line bg-card-2 px-3 py-2 text-sm text-ink-2">{fit.note} <button className="ml-1 text-hi hover:underline" onClick={fit.clearNote}>Dismiss</button></div>}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[360px_minmax(0,1fr)]">
        <div className="space-y-4">
          <Panel title="Package" icon={<Wrench size={16} />} actions={<Link className="text-xs text-hi hover:underline" to={fixLink('heatfix', building, measures)}>Open in HeatFix</Link>}>
            {!opts ? <Loading /> : <MeasurePicker options={opts} value={measures} onChange={setMeasures} compact />}
          </Panel>
          <Panel title="Assumptions" icon={<SlidersHorizontal size={16} />}
            actions={<button className="flex items-center gap-1 text-xs text-hi hover:underline" onClick={() => meta && setDraft(Object.fromEntries(Object.entries(meta.values).map(([k, v]) => [k, String(v)])))}><RotateCcw size={12} />Reset</button>}>
            {!meta ? <Loading /> : (
              <div className="space-y-2">
                {Object.keys(LABELS).map((k) => (
                  <label key={k} className="flex items-center justify-between gap-3 text-sm" title={meta.notes[k]}>
                    <span className="min-w-0 text-ink-2">{LABELS[k][0]} <span className="text-[11px] text-ink-3">{LABELS[k][1]}</span></span>
                    <input id={`roi-${k}`} type="number" step="any" min={meta.limits[k][0]} max={meta.limits[k][1]} className={`field num w-24 text-right ${overrides?.[k] !== undefined ? 'border-lv-yellow/60' : ''}`}
                      value={draft[k] ?? ''} onChange={(e) => setDraft({ ...draft, [k]: e.target.value })} />
                  </label>
                ))}
                {isAdmin && overrides && Object.keys(overrides).length > 0 && (
                  <button className="btn mt-2 w-full justify-center" onClick={async () => {
                    try { const r = await api.saveRoiAssumptions(overrides); setMeta({ ...meta, values: r.values }); toast('ok', 'Saved as the default assumptions for everyone.') }
                    catch (e) { toast('error', (e as Error).message) }
                  }}><Save size={14} />Save as defaults (Admin)</button>
                )}
                <div className="pt-1"><Note>Yellow fields differ from the saved defaults. Hover a label for its source or reasoning.</Note></div>
              </div>
            )}
          </Panel>
        </div>

        <div className="space-y-4">
          {!measures.length && <Panel title="Choose a package"><p className="text-sm text-ink-2">Pick measures on the left, or come here from HeatFix or the Budget Optimiser.</p></Panel>}
          {measures.length > 0 && !res && <Panel><Loading label="Simulating and costing…" /></Panel>}
          {res && f && (
            <>
              <Panel title={`${res.building_name}: ${res.measure_labels.join(' + ')}`} icon={<IndianRupee size={16} />}
                actions={<div className="flex items-center gap-1.5"><DataChip kind="estimate" />{busy && <span className="text-xs text-ink-3">updating…</span>}</div>}>
                <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
                  <Kpi label="Capital cost" value={inrShort(f.capex)} sub={`range ${inrShort(f.capex_low)} to ${inrShort(f.capex_high)}`} />
                  <Kpi label="Net present value" value={inrShort(f.cases.central.npv)} sub={`low ${inrShort(f.cases.low.npv)} · high ${inrShort(f.cases.high.npv)}`}
                    tone={f.cases.central.npv >= 0 ? 'good' : 'bad'} />
                  <Kpi label="Payback (central)" value={f.cases.central.payback_years == null ? 'Not within horizon' : `${f.cases.central.payback_years} years`}
                    sub={`low case ${f.cases.low.payback_years ?? '–'} · high ${f.cases.high.payback_years ?? '–'} years`} />
                  <Kpi label="Break-even value per worker-shift" value={f.break_even_value_per_worker_shift == null ? 'n/a' : inr(f.break_even_value_per_worker_shift)}
                    sub={f.break_even_value_per_worker_shift === 0 ? 'Pays back on electricity alone' : `pays back if a worker-shift is worth more (you entered ${inr(f.assumptions.value_per_worker_shift)})`} />
                </div>
                <div className="mt-4 grid gap-3 text-sm sm:grid-cols-2 xl:grid-cols-4">
                  <Line2 k="Productivity gain / year" v={`${inrShort(f.cases.low.productivity_per_year)} – ${inrShort(f.cases.high.productivity_per_year)}`} />
                  <Line2 k="Electricity / year" v={`${f.energy_net_per_year >= 0 ? '+' : ''}${inrShort(f.energy_net_per_year)}`} />
                  <Line2 k="Upkeep / year" v={`−${inrShort(f.om_per_year)}`} />
                  <Line2 k="Worker-hours out of High heat / year" v={f.annual_worker_hours_high_avoided.toLocaleString('en-IN')} />
                </div>
                <div className="mt-4 flex flex-wrap gap-2">
                  <Link className="btn" to={fixLink('heatfix', building, measures)}><ArrowLeft size={14} />Heat effect in HeatFix</Link>
                  <button className="btn btn-primary" onClick={() => setSaving(true)}><BookmarkPlus size={15} />Save as plan</button>
                  <Link className="btn" to="/budget">Compare across the estate</Link>
                </div>
              </Panel>
              <Panel title={`Cumulative discounted cash flow (${f.assumptions.horizon_years} years, ${f.assumptions.discount_rate_pct}% discount rate)`}>
                <ResponsiveContainer width="100%" height={260}>
                  <ComposedChart data={chart} margin={{ top: 8, right: 12, bottom: 0, left: 10 }}>
                    <CartesianGrid stroke="#262a31" vertical={false} />
                    <XAxis dataKey="year" stroke="#70757E" fontSize={11} tickLine={false} tickFormatter={(v: number) => `Y${v}`} />
                    <YAxis stroke="#70757E" fontSize={11} tickLine={false} tickFormatter={(v: number) => inrShort(v)} width={70} />
                    <Tooltip contentStyle={{ background: '#202329', border: '1px solid #3a3e46', borderRadius: 10, fontSize: 12 }} labelFormatter={(l) => `Year ${l}`} formatter={(v) => inr(Number(v))} />
                    <Legend wrapperStyle={{ fontSize: 12 }} />
                    <ReferenceLine y={0} stroke="#70757E" />
                    <Bar isAnimationActive={false} dataKey="flow" name="Cash flow (central)" fill="#E53935" fillOpacity={0.45} />
                    <Line isAnimationActive={false} dataKey="cumulative" name="Cumulative, central" stroke="#F5F5F5" strokeWidth={2.2} dot={false} />
                    <Line isAnimationActive={false} dataKey="low" name="Low productivity case" stroke="#FF8A3D" strokeDasharray="4 3" dot={false} />
                    <Line isAnimationActive={false} dataKey="high" name="High productivity case" stroke="#3DBE7A" strokeDasharray="4 3" dot={false} />
                  </ComposedChart>
                </ResponsiveContainer>
              </Panel>
              <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                <Panel title="Line items" bodyClass="p-0">
                  <div className="overflow-x-auto"><table className="w-full min-w-[480px] text-sm">
                    <thead><tr className="border-b border-line text-left text-xs text-ink-3">{['Measure', 'Quantity', 'Capital', 'Upkeep/yr', 'Life'].map((h) => <th key={h} className="px-4 py-2 font-normal">{h}</th>)}</tr></thead>
                    <tbody>{f.items.map((i) => (
                      <tr key={i.id} className="border-b border-line last:border-0">
                        <td className="px-4 py-2">{i.label}{(i.kwh_used_per_year > 0 || i.kwh_generated_per_year > 0) && <div className="text-[11px] text-ink-3">{i.kwh_generated_per_year ? `+${i.kwh_generated_per_year.toLocaleString('en-IN')} kWh/yr generated` : `${i.kwh_used_per_year.toLocaleString('en-IN')} kWh/yr used`}</div>}</td>
                        <td className="num px-4 py-2 whitespace-nowrap">{i.quantity.toLocaleString('en-IN')} {i.unit}</td>
                        <td className="num px-4 py-2">{inrShort(i.capex)}</td><td className="num px-4 py-2">{inrShort(i.om_per_year)}</td><td className="num px-4 py-2">{i.life_yr} y</td>
                      </tr>))}</tbody>
                  </table></div>
                </Panel>
                <Panel title="How the benefit is counted">
                  <ul className="space-y-2 text-sm text-ink-2">
                    <li><b className="text-ink">Productivity:</b> output lost = slope × degrees of indoor air above {f.assumptions.t_ref_c} °C during shifts. The package cuts that excess by {f.excess_degC_drop.toFixed(2)} °C on average in the reference month, counted for {f.assumptions.hot_months} hot months a year.</li>
                    <li><b className="text-ink">Evidence:</b> {f.source.finding} <a className="text-hi hover:underline" href={f.source.url} target="_blank" rel="noreferrer">{f.source.title}</a>. Using it for indoor shift temperatures is a HeatShed assumption; the low and high cases (1% and 3% per °C) are a sensitivity range, not from the paper.</li>
                    <li><b className="text-ink">Not counted</b> (so nothing is counted twice or invented): {f.not_counted.join('; ')}.</li>
                  </ul>
                </Panel>
              </div>
              <p className="text-center text-[11px] text-ink-3">{res.caveat}</p>
            </>
          )}
        </div>
      </div>
      {saving && res && <SavePlan building={building} measures={measures} source="heatroi" defaultName={`${building}: ${res.measure_labels.join(' + ')}`}
        onClose={() => setSaving(false)} onSaved={(p) => { setSaving(false); toast('ok', `Plan “${p.name}” saved.`) }} />}
    </div>
  )
}

function Kpi({ label, value, sub, tone }: { label: string; value: string; sub?: string; tone?: 'good' | 'bad' }) {
  return (
    <div className="rounded-xl bg-white/[0.03] px-3 py-2.5">
      <div className="text-xs text-ink-3">{label}</div>
      <div className={`num mt-1 text-xl font-semibold ${tone === 'good' ? 'text-lv-green' : tone === 'bad' ? 'text-lv-red' : ''}`}>{value}</div>
      {sub && <div className="mt-0.5 text-[11px] text-ink-3">{sub}</div>}
    </div>
  )
}
function Line2({ k, v }: { k: string; v: string }) {
  return <div className="flex items-baseline justify-between gap-2 border-b border-line pb-1.5"><span className="text-ink-2">{k}</span><span className="num">{v}</span></div>
}
