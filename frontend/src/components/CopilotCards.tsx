/* Structured Copilot results. Every value shown here is the backend tool's own result (the same
   functions the app's pages use); the language model never supplies these numbers. */
/* eslint-disable @typescript-eslint/no-explicit-any */
import { Link } from 'react-router-dom'
import { CartesianGrid, ComposedChart, Legend, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { ArrowRight, Download, FileText } from 'lucide-react'
import { api } from '../lib/api'
import type { CopilotCard } from '../lib/types'
import { DataChip } from './ui'
import { useToast } from './overlay'
import { fmtDate, fmtDateTime, fmtWall } from '../lib/format'

const inr = (v: number | null | undefined) => {
  if (v == null || Number.isNaN(v)) return '—'
  const n = Math.round(Math.abs(v)).toString()
  const g = n.length > 3 ? n.slice(0, -3).replace(/\B(?=(\d{2})+(?!\d))/g, ',') + ',' + n.slice(-3) : n
  return `${v < 0 ? '−' : ''}₹${g}`
}
const num = (v: number | null | undefined, d = 1) => (v == null ? '—' : v.toLocaleString('en-IN', { maximumFractionDigits: d }))
const LEVEL: Record<string, string> = { Normal: '#3DBE7A', Caution: '#F2C94C', Elevated: '#FF8A3D', Severe: '#FF4D4D' }

function Shell({ c, chip, children }: { c: CopilotCard; chip?: Parameters<typeof DataChip>[0]['kind']; children: React.ReactNode }) {
  return (
    <div className="mt-3 overflow-hidden rounded-xl border border-line-2 bg-black/10">
      <div className="flex flex-wrap items-center gap-2 border-b border-line px-3 py-2">
        <span className="min-w-0 flex-1 text-[13px] font-medium">{c.title}</span>
        {chip && <DataChip kind={chip} />}
        {c.link && <Link to={c.link} className="flex items-center gap-1 text-[11px] text-hi hover:underline">Open page<ArrowRight size={11} /></Link>}
      </div>
      <div className="p-3 text-[13px]">{children}</div>
    </div>
  )
}

function Table({ head, rows }: { head: string[]; rows: (string | number | React.ReactNode)[][] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-[12.5px]">
        <thead><tr className="text-left text-ink-3">{head.map((h, i) => <th key={i} className={`py-1 pr-3 font-normal ${i ? 'text-right' : ''}`}>{h}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => <tr key={i} className="border-t border-line">{r.map((x, j) => <td key={j} className={`py-1 pr-3 ${j ? 'text-right tabular-nums whitespace-nowrap' : ''}`}>{x}</td>)}</tr>)}</tbody>
      </table>
    </div>
  )
}

function Kpis({ items }: { items: [string, React.ReactNode][] }) {
  return (
    <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
      {items.map(([k, v]) => <div key={k} className="rounded-lg bg-white/[0.04] px-2.5 py-2"><div className="text-[11px] text-ink-3">{k}</div><div className="mt-0.5 font-semibold tabular-nums">{v}</div></div>)}
    </div>
  )
}

function Bars({ rows }: { rows: { label: string; value: number; text: string; color?: string }[] }) {
  const max = Math.max(...rows.map((r) => r.value), 1)
  return (
    <div className="space-y-1.5">
      {rows.map((r) => (
        <div key={r.label} className="grid grid-cols-[5.5rem_minmax(0,1fr)_auto] items-center gap-2">
          <span className="truncate text-ink-2">{r.label}</span>
          <span className="h-2.5 rounded-full bg-white/[0.06]"><span className="block h-full rounded-full" style={{ width: `${(100 * r.value) / max}%`, background: r.color ?? 'var(--color-brand)' }} /></span>
          <span className="text-right tabular-nums text-[12px]">{r.text}</span>
        </div>
      ))}
    </div>
  )
}

function ReportButton({ path, title }: { path: string; title: string }) {
  const toast = useToast()
  return <button className="btn h-8 text-xs" onClick={() => api.download(path).catch((e) => toast('error', (e as Error).message))}><Download size={13} />{title}</button>
}

function Ranking({ c }: { c: CopilotCard }) {
  const d = c.data
  return (
    <Shell c={c} chip="simulated">
      <Bars rows={d.hottest_now.map((h: any) => ({ label: h.id, value: h.peak_24h_wbgt_est ?? h.wbgt_est, text: `${num(h.peak_24h_wbgt_est ?? h.wbgt_est)} °C`, color: LEVEL[h.level] }))} />
      <div className="mt-2 text-[11px] text-ink-3">{d.ranking_basis ?? 'WBGT estimate now'} · {d.alerts.active} active alerts · {d.work_orders.open} open work orders · plant clock {fmtDateTime(d.plant_clock)}</div>
    </Shell>
  )
}

function Building({ c }: { c: CopilotCard }) {
  const d = c.data, n = d.now
  return (
    <Shell c={c} chip="simulated">
      <Kpis items={[['Level now', <span key="lv" style={{ color: LEVEL[d.level] }}>{d.level}</span>], ['WBGT est', `${num(n.wbgt_est)} °C`], ['Indoor air', `${num(n.t_in)} °C`], ['Roof', `${num(n.t_roof)} °C`]]} />
      <div className="mt-2 text-[12px] text-ink-2">{d.roof} · {d.air_changes_per_hour} air changes/h · {d.machine_heat_w_m2} W/m² machines · {d.workers} workers ({d.workload})
        {d.installed_measures.length > 0 && <> · installed: {d.installed_measures.join(', ')}</>}</div>
    </Shell>
  )
}

function Diagnosis({ c }: { c: CopilotCard }) {
  const d = c.data
  return (
    <Shell c={c} chip="estimate">
      <ul className="space-y-1.5">{d.causes.filter((x: any) => x.status !== 'unlikely').map((x: any) => (
        <li key={x.cause}><span className="font-medium">{x.cause}</span> <span className="text-ink-3">· {x.status}, {x.confidence} confidence</span>
          <div className="text-[11.5px] text-ink-3">{x.evidence.slice(0, 2).join(' · ')}</div></li>))}</ul>
      {d.missing_information?.length > 0 && <div className="mt-2 text-[11.5px] text-lv-yellow">Missing information: {d.missing_information.map((m: any) => (typeof m === 'string' ? m : m.item ?? m.label ?? JSON.stringify(m))).join('; ')}</div>}
      <div className="mt-1 text-[11px] text-ink-3">{d.method}</div>
    </Shell>
  )
}

function FixCompare({ c }: { c: CopilotCard }) {
  const d = c.data
  return (
    <Shell c={c} chip="simulated">
      <Table head={['Measure (one at a time)', 'WBGT drop', 'Worker-h out of High / month', 'Cost (central)', '₹ per worker-h']}
        rows={d.options.map((o: any) => [<span key="m">{o.label}{o.id === d.most_effective && <span className="ml-1 text-[10px] text-hi">most effective</span>}{o.id === d.best_value && <span className="ml-1 text-[10px] text-lv-green">best value</span>}</span>,
          `−${num(o.wbgt_drop, 2)} °C`, num(o.worker_hours_high_avoided_month, 0), inr(o.capex_central), o.inr_per_worker_hour_avoided ? inr(o.inr_per_worker_hour_avoided) : '—'])} />
      <div className="mt-2 text-[11px] text-ink-3">Baseline shift WBGT est {d.baseline.shift_mean_wbgt} °C · {d.reference} · costs are planning estimates, not quotes</div>
    </Shell>
  )
}

function BeforeAfter({ c }: { c: CopilotCard }) {
  const d = c.data, b = d.before, a = d.after
  return (
    <Shell c={c} chip="simulated">
      <Table head={['', 'Before', 'After']} rows={[['Shift-average WBGT est', `${b.shift_mean_wbgt} °C`, `${a.shift_mean_wbgt} °C`], ['Peak indoor air', `${b.peak_t_in} °C`, `${a.peak_t_in} °C`],
        ['Shift hours at High or worse', b.shift_hours_high_or_worse, a.shift_hours_high_or_worse], ['Worker-hours at High or worse', num(b.worker_hours_high_or_worse, 0), num(a.worker_hours_high_or_worse, 0)]]} />
      <div className="mt-2 text-[11px] text-ink-3">{d.measures.join(' + ')} · {d.reference}</div>
    </Shell>
  )
}

function Roi({ c }: { c: CopilotCard }) {
  const d = c.data
  return (
    <Shell c={c} chip="estimate">
      <Kpis items={[['Up-front cost', inr(d.capex)], ['NPV (central)', inr(d.npv.central)], ['Payback (central)', d.payback_years.central != null ? `${d.payback_years.central} yr` : 'beyond horizon'],
        ['Break-even per worker-shift', inr(d.break_even_value_per_worker_shift)]]} />
      <div className="mt-2 text-[12px] text-ink-2">NPV range {inr(d.npv.low)} (low) to {inr(d.npv.high)} (high) · cost range {inr(d.capex_range[0])}–{inr(d.capex_range[1])} · assumed {inr(d.value_per_worker_shift_used)} per worker-shift</div>
      <div className="mt-1 text-[11px] text-ink-3">{d.basis}</div>
    </Shell>
  )
}

function Budget({ c }: { c: CopilotCard }) {
  const d = c.data
  return (
    <Shell c={c} chip="estimate">
      <Kpis items={[['Budget', inr(d.budget)], ['Allocated', inr(d.spent)], ['Remaining', inr(d.remaining)], ['Worker-h out of High / yr', num(d.worker_hours_out_of_high_heat_per_year, 0)]]} />
      <div className="mt-2"><Table head={['Building', 'Measures', 'Cost']} rows={d.picks.map((p: any) => [p.building, p.measures.join(' + '), inr(p.capex)])} /></div>
      <ul className="mt-2 list-disc space-y-0.5 pl-4 text-[12px] text-ink-2">{d.picks.slice(0, 6).map((p: any) => <li key={p.building}><b>{p.building}</b>: {p.why}</li>)}</ul>
      <div className="mt-2 text-[11px] text-ink-3">Goal: {d.goal} · {d.solver} · optimiser score {num(d.optimiser_value, 0)} vs {num(d.vs_ranked_list, 0)} for a ranked list · {d.assumptions}</div>
    </Shell>
  )
}

function Alerts({ c }: { c: CopilotCard }) {
  const d = c.data
  return (
    <Shell c={c} chip="simulated">
      {d.alerts.length === 0 ? <div className="text-ink-3">No matching alerts.</div>
        : <Table head={['Alert', 'Building', 'Peak', 'Now', 'Workflow']} rows={d.alerts.map((a: any) => [`#${a.id}`, a.building, a.severity, a.now ?? '—', a.workflow])} />}
    </Shell>
  )
}

function WorkOrders({ c }: { c: CopilotCard }) {
  const d = c.data
  return (
    <Shell c={c}>
      {d.work_orders.length === 0 ? <div className="text-ink-3">No matching work orders.</div>
        : <Table head={['#', 'Building', 'Title', 'Status', 'Due']} rows={d.work_orders.map((w: any) => [`#${w.id}`, w.building, w.title, w.status.replace('_', ' '), <span key="due" className={w.overdue ? 'text-lv-red' : ''}>{w.due ? fmtDate(w.due) : '—'}</span>])} />}
    </Shell>
  )
}

function History({ c }: { c: CopilotCard }) {
  const d = c.data
  return (
    <Shell c={c} chip="simulated">
      <div className="h-44">
        <ResponsiveContainer>
          <ComposedChart data={d.series} margin={{ top: 4, right: 8, bottom: 0, left: -18 }}>
            <CartesianGrid stroke="rgba(255,255,255,0.06)" vertical={false} />
            <XAxis dataKey="ts" tickFormatter={(t: string) => t.slice(11, 16)} tick={{ fontSize: 10, fill: '#8B93A7' }} minTickGap={28} />
            <YAxis tick={{ fontSize: 10, fill: '#8B93A7' }} domain={['auto', 'auto']} unit="°" />
            <Tooltip contentStyle={{ background: '#151a24', border: '1px solid #2a3142', fontSize: 12 }} labelFormatter={(t) => fmtDateTime(String(t))} />
            <Legend wrapperStyle={{ fontSize: 11 }} />
            <Line dataKey="t_in" name="Indoor air" stroke="#FF8A3D" dot={false} strokeWidth={2} />
            <Line dataKey="wbgt_est" name="WBGT est" stroke="#FF4D4D" dot={false} strokeWidth={1.5} />
            <Line dataKey="t_out" name="Outdoor" stroke="#64B5F6" dot={false} strokeWidth={1} strokeDasharray="4 3" />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <div className="mt-1 text-[11px] text-ink-3">{fmtDateTime(d.from)} to {fmtDateTime(d.to)} · {d.data_class}</div>
    </Shell>
  )
}

function Heatwave({ c }: { c: CopilotCard }) {
  const d = c.data
  return (
    <Shell c={c} chip="simulated">
      <Table head={['Building', 'Worker-h at High+ (now → heatwave)', 'Shift WBGT est', 'Peak indoor']}
        rows={d.buildings.slice(0, 8).map((b: any) => [b.building_id, `${num(b.reference.worker_hours_high_or_worse, 0)} → ${num(b.heatwave.worker_hours_high_or_worse, 0)}`,
          `${b.reference.shift_mean_wbgt} → ${b.heatwave.shift_mean_wbgt} °C`, `${b.heatwave.peak_t_in} °C`])} />
      <div className="mt-2 text-[11px] text-ink-3">{d.assumption} {d.reference_period}. {d.data_class}.</div>
    </Shell>
  )
}

function Plan({ c }: { c: CopilotCard }) {
  const d = c.data
  return (
    <Shell c={c} chip="simulated">
      <Kpis items={[['Budget', inr(d.budget)], ['Allocated', inr(d.spent)], ['Remaining', inr(d.remaining)], ['Work orders proposed', `${d.proposals.length} (unconfirmed)`]]} />
      <div className="mt-3 text-[12px] font-medium">Priority buildings in the heatwave</div>
      <div className="mt-1 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
        {d.priority_buildings.map((b: any) => (
          <div key={b.building} className="rounded-lg border border-line p-2.5">
            <div className="flex items-baseline justify-between gap-2"><span className="font-semibold">{b.building}</span><span className="truncate text-[11px] text-ink-3">{b.name}</span></div>
            <div className="mt-1 text-[12px]">{num(b.heatwave.worker_hours_high_or_worse, 0)} worker-h at High+ <span className="text-ink-3">(was {num(b.reference.worker_hours_high_or_worse, 0)})</span></div>
            <div className="mt-1 text-[11.5px] text-ink-2">Causes: {b.likely_causes.join(', ') || 'no single cause'}</div>
            <div className="mt-1 text-[11.5px] text-ink-3">Best single measures: {b.best_measures.slice(0, 2).map((m: any) => `${m.label} (−${m.wbgt_drop} °C)`).join(', ') || '—'}</div>
          </div>))}
      </div>
      <div className="mt-3 text-[12px] font-medium">Investment portfolio ({d.investment.solver})</div>
      <Table head={['Building', 'Measures', 'Cost']} rows={d.investment.picks.map((p: any) => [p.building, p.measures.join(' + '), inr(p.capex)])} />
      <ul className="mt-1.5 list-disc space-y-0.5 pl-4 text-[11.5px] text-ink-3">{d.investment.picks.map((p: any) => <li key={p.building}><b className="text-ink-2">{p.building}</b>: {p.why}</li>)}</ul>
      <p className="mt-1 text-[11.5px] text-ink-3">The optimiser picks the package set with the most worker-hours moved out of High heat for the whole budget, so a priority shed may get a cheaper measure than its single most effective one.</p>
      <div className="mt-2 rounded-lg bg-lv-yellow/[0.07] p-2 text-[12px] text-ink-2">{d.worker_protection[0]}</div>
      <div className="mt-2 flex flex-wrap items-center gap-2"><ReportButton path={d.report.download} title={d.report.title} /><span className="text-[11px] text-ink-3">{d.data_class}</span></div>
      <details className="mt-2 text-[11px] text-ink-3"><summary className="cursor-pointer">Steps run ({d.steps.length})</summary>
        <ol className="mt-1 list-decimal pl-5">{d.steps.map((s: any, i: number) => <li key={i}><span className="font-mono">{s.name}</span> · {s.summary}</li>)}</ol></details>
    </Shell>
  )
}

function Weather({ c }: { c: CopilotCard }) {
  const d = c.data
  if (!d.available) return <Shell c={c}><div className="text-lv-yellow">Live weather unavailable: {String(d.error)}. {d.note}</div></Shell>
  return (
    <Shell c={c} chip="real">
      <Kpis items={[['Air', `${d.now.temperature_2m} °C`], ['Humidity', `${d.now.relative_humidity_2m}%`], ['Feels like', `${d.now.apparent_temperature} °C`], ['Freshness', d.freshness]]} />
      <div className="mt-2 text-[11px] text-ink-3">{d.data_class} · fetched {fmtWall(d.fetched_at)}</div>
    </Shell>
  )
}

function Satellite({ c }: { c: CopilotCard }) {
  const d = c.data
  if (!d.date) return <Shell c={c}><div className="text-ink-3">No Landsat scene loaded.</div></Shell>
  return (
    <Shell c={c} chip="satellite">
      <Kpis items={[['Scene date', fmtDate(d.date)], ['Valid pixels', `${num(d.valid_pixels, 0)} / ${num(d.total_pixels, 0)}`], ['Campus pixels', num(d.campus_pixels_valid, 0)], ['Usable for campus', d.usable_for_campus ? 'Yes' : 'No']]} />
      <div className="mt-2 text-[11px] text-ink-3">{d.what_it_is}</div>
    </Shell>
  )
}

function Report({ c }: { c: CopilotCard }) {
  const d = c.data
  return (
    <Shell c={c}>
      <div className="flex flex-wrap items-center gap-3"><FileText size={18} className="text-hi" /><ReportButton path={d.download} title={d.title} /><span className="text-[11.5px] text-ink-3">{d.contents}</span></div>
    </Shell>
  )
}

function Options({ c }: { c: CopilotCard }) {
  const d = c.data
  return (
    <Shell c={c} chip="estimate">
      <Table head={['Measure', 'Applies', 'Cost (central)']} rows={d.options.map((o: any) => [o.label, o.applicable ? 'yes' : (o.reason ?? 'no'), inr(o.capex_central)])} />
    </Shell>
  )
}

const RENDER: Record<string, (p: { c: CopilotCard }) => React.ReactElement> = {
  ranking: Ranking, building: Building, diagnosis: Diagnosis, fix_compare: FixCompare, before_after: BeforeAfter, roi: Roi, budget: Budget,
  alerts: Alerts, work_orders: WorkOrders, history: History, heatwave: Heatwave, plan: Plan, weather: Weather, satellite: Satellite, report: Report, options: Options,
}

export function CopilotCards({ cards }: { cards: CopilotCard[] }) {
  return <>{cards.map((c, i) => {
    const R = RENDER[c.type]
    if (!R) return null
    try { return <R key={i} c={c} /> } catch { return null }
  })}</>
}
