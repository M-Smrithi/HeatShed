import { useEffect, useState } from 'react'
import { Save, Settings as Cog } from 'lucide-react'
import { api } from '../lib/api'
import { useSim } from '../lib/sim'
import type { AlertConfig } from '../lib/types'
import { ErrorBox, Note, PageHeader, Panel } from '../components/ui'

const SFIELDS: [string, string][] = [
  ['indoor_temp_medium', 'Indoor air: Medium from (°C)'], ['indoor_temp_high', 'Indoor air: High from (°C)'],
  ['indoor_temp_critical', 'Indoor air: Critical from (°C)'], ['outdoor_low_c', 'Outdoor advisory: Low from (°C)'],
  ['outdoor_medium_c', 'Outdoor advisory: Medium from (°C)'],
]

function TemperatureRules({ onSaved }: { onSaved: (m: string | null, e: string | null) => void }) {
  const [d, setD] = useState<Record<string, string> | null>(null)
  useEffect(() => { api.alertSettings().then((r) => setD(Object.fromEntries(Object.entries(r.values).map(([k, v]) => [k, String(v)])))).catch(() => setD(null)) }, [])
  if (!d) return null
  return (
    <Panel title="Temperature rules (all buildings)" icon={<Cog size={16} />}>
      <form className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5" onSubmit={async (e) => {
        e.preventDefault()
        try { await api.updateAlertSettings(Object.fromEntries(Object.entries(d).map(([k, v]) => [k, Number(v)]))); onSaved('Saved temperature rules. They apply from the current plant-clock time.', null) }
        catch (er) { onSaved(null, (er as Error).message) }
      }}>
        {SFIELDS.map(([k, l]) => (
          <label key={k} className="block text-sm"><span className="mb-1 block text-ink-2">{l}</span>
            <input id={`s-${k}`} type="number" step={0.5} className="field num w-full" value={d[k] ?? ''} onChange={(e) => setD({ ...d, [k]: e.target.value })} /></label>
        ))}
        <div className="flex items-end gap-3 sm:col-span-2 lg:col-span-5"><button className="btn btn-primary"><Save size={15} />Save temperature rules</button>
          <Note>A building alert takes the higher of the WBGT rule and the indoor-temperature rule. Outdoor advisories are estate-wide and never replace building alerts. Demo defaults, not safety standards.</Note></div>
      </form>
    </Panel>
  )
}

function CostTable() {
  const [cat, setCat] = useState<Awaited<ReturnType<typeof api.fixCatalogue>> | null>(null)
  const [d, setD] = useState<Record<string, string>>({})
  const [msg, setMsg] = useState<string | null>(null)
  const load = () => api.fixCatalogue().then((c) => { setCat(c); setD(Object.fromEntries(c.measures.map((m) => [m.id, String(m.unit_cost.central)]))) })
  useEffect(() => { void load() }, [])
  if (!cat) return null
  async function save(id: string, v: number | null) {
    try { await api.setMeasureCost(id, v); setMsg(v == null ? 'Cost reset to the HeatShed default.' : 'Cost saved. HeatFix, HeatROI and the optimiser use it from now on.'); await load() }
    catch (e) { setMsg((e as Error).message) }
  }
  return (
    <Panel title="HeatFix unit costs (central estimate)" icon={<Cog size={16} />} bodyClass="p-0">
      <div className="overflow-x-auto"><table className="w-full min-w-[640px] text-sm">
        <thead><tr className="border-b border-line text-left text-xs text-ink-3">{['Measure', 'Low', 'Central (₹ per unit)', 'High', ''].map((h) => <th key={h} className="px-4 py-2 font-normal">{h}</th>)}</tr></thead>
        <tbody>{cat.measures.map((m) => (
          <tr key={m.id} className="border-b border-line last:border-0">
            <td className="px-4 py-2">{m.label}{!m.modelled && <span className="ml-2 text-[11px] text-lv-yellow">not modelled</span>}</td>
            <td className="num px-4 py-2 text-ink-2">{m.unit_cost.low.toLocaleString('en-IN')}</td>
            <td className="px-4 py-2"><input id={`cost-${m.id}`} type="number" min={1} className={`field num w-32 text-right ${m.unit_cost.edited ? 'border-lv-yellow/60' : ''}`} value={d[m.id] ?? ''} onChange={(e) => setD({ ...d, [m.id]: e.target.value })} /></td>
            <td className="num px-4 py-2 text-ink-2">{m.unit_cost.high.toLocaleString('en-IN')}</td>
            <td className="px-4 py-2"><div className="flex justify-end gap-1.5">
              <button className="btn h-8 text-xs" disabled={Number(d[m.id]) === m.unit_cost.central || !(Number(d[m.id]) > 0)} onClick={() => void save(m.id, Number(d[m.id]))}>Save</button>
              {m.unit_cost.edited && <button className="btn h-8 text-xs" onClick={() => void save(m.id, null)}>Reset</button>}</div></td>
          </tr>))}</tbody>
      </table></div>
      <div className="space-y-1 px-4 py-3">{msg && <p className="text-xs text-lv-green">{msg}</p>}<Note>{cat.source_note} Low and high scale with your central value.</Note></div>
    </Panel>
  )
}

const FIELDS: [keyof AlertConfig, string, number][] = [
  ['reference_wbgt', 'Elevated threshold (°C)', 0.5], ['yellow_offset', 'Caution starts below it by (°C)', 0.5],
  ['red_offset', 'Severe starts above it by (°C)', 0.5], ['persistence_readings', 'Hours before a level changes', 1],
  ['clear_margin', 'Clear margin (°C)', 0.1], ['escalate_after_hours', 'Escalate unacknowledged Severe after (h)', 1],
]

export default function Settings() {
  const { refresh } = useSim()
  const [cfg, setCfg] = useState<Record<string, AlertConfig> | null>(null)
  const [draft, setDraft] = useState<Record<string, Record<string, string>>>({})
  const [msg, setMsg] = useState<string | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const load = () => api.alertConfig().then((c) => {
    setCfg(c)
    setDraft(Object.fromEntries(Object.entries(c).map(([k, v]) => [k, Object.fromEntries(FIELDS.map(([f]) => [f, String(v[f])]))])))
  }).catch((e: Error) => setErr(e.message))
  useEffect(() => { void load() }, [])

  async function save(cls: string) {
    setErr(null); setMsg(null)
    try {
      const values = Object.fromEntries(FIELDS.map(([f]) => [f, Number(draft[cls][f])]))
      await api.updateAlertConfig(cls, values)
      await load(); await refresh()
      setMsg(`Saved ${cls} thresholds. They apply from the current plant-clock time; existing alerts are kept as they were.`)
    } catch (e) { setErr((e as Error).message) }
  }

  return (
    <div>
      <PageHeader title="Settings" subtitle="Alert thresholds per workload class. These are demo settings: on a real site a competent person sets them from the chosen guidance (for example ISO 7243 or ACGIH tables)." />
      {err && <div className="mb-4"><ErrorBox message={err} /></div>}
      {msg && <div className="mb-4 rounded-xl border border-lv-green/40 bg-lv-green/10 px-4 py-3 text-sm text-green-200">{msg}</div>}
      <div className="mb-4"><TemperatureRules onSaved={(m, e) => { setMsg(m); setErr(e) }} /></div>
      <div className="mb-4 grid gap-4 lg:grid-cols-3">
        {cfg && Object.values(cfg).map((c) => (
          <Panel key={c.workload_class} title={`${c.workload_class[0].toUpperCase()}${c.workload_class.slice(1)} work`} icon={<Cog size={16} />}>
            <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); void save(c.workload_class) }}>
              {FIELDS.map(([f, label, step]) => (
                <label key={f} className="flex items-center justify-between gap-3 text-sm">
                  <span className="text-ink-2">{label}</span>
                  <input id={`${c.workload_class}-${f}`} type="number" step={step} className="field num w-24 text-right"
                    value={draft[c.workload_class]?.[f] ?? ''} onChange={(e) => setDraft((d) => ({ ...d, [c.workload_class]: { ...d[c.workload_class], [f]: e.target.value } }))} />
                </label>
              ))}
              <div className="num rounded-lg bg-white/[0.03] px-3 py-2 text-xs text-ink-2">
                Now: Caution {c.thresholds.yellow.toFixed(1)} · Elevated {c.thresholds.orange.toFixed(1)} · Severe {c.thresholds.red.toFixed(1)} °C WBGT est
              </div>
              <button className="btn btn-primary w-full justify-center"><Save size={15} />Save {c.workload_class}</button>
              <Note>{c.source_note}</Note>
            </form>
          </Panel>
        ))}
      </div>
      <CostTable />
    </div>
  )
}
