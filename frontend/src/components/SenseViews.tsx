import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { BrainCircuit, CloudSun, Factory, Radio, Thermometer } from 'lucide-react'
import { CartesianGrid, ComposedChart, Legend, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import type { Device, KinfraSense, MlBuildingPrediction, OrnlEvaluation, SensorReading } from '../lib/types'
import { c1, fmtDayTime, fmtTime, fmtWall, fmtDateTime, fmtDayLabel } from '../lib/format'
import { HealthBadge } from './AdminDevices'
import { DataChip, ErrorBox, Loading, Note, Panel } from './ui'

const axis = { stroke: '#70757E', fontSize: 11, tickLine: false, axisLine: { stroke: '#2b2f36' } }
const tip = { contentStyle: { background: '#202329', border: '1px solid #3a3e46', borderRadius: 10, fontSize: 12 }, labelStyle: { color: '#A9ADB5' } }
const tick = (ts: string) => (ts.slice(11, 16) === '00:00' ? fmtDayTime(ts).replace(' 00:00', '') : fmtTime(ts))
const localTick = (iso: string) => new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })

/** ML surrogate next to the physics model for a demo building. */
export function MlView({ buildingId, hours }: { buildingId: string; hours: number }) {
  const { isAdmin } = useAuth()
  const [d, setD] = useState<MlBuildingPrediction | null>(null)
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => { setD(null); setErr(null); api.mlPredictBuilding(buildingId, hours).then(setD).catch((e: Error) => setErr(e.message)) }, [buildingId, hours])
  if (err) return (
    <Panel title="ML estimate" icon={<BrainCircuit size={16} />}>
      <p className="text-sm text-ink-2">{err}</p>
      {isAdmin && <Link className="btn mt-3" to="/admin?tab=ml">Open ML models</Link>}
      <div className="mt-3"><Note>Nothing is shown until a model has passed its validation gates and been promoted.</Note></div>
    </Panel>
  )
  if (!d) return <Panel><Loading label="Running the ML model…" /></Panel>
  return (
    <Panel title={`ML estimate vs physics model · ${d.model}`} icon={<BrainCircuit size={16} />} actions={<DataChip kind="ml" />}>
      <ResponsiveContainer width="100%" height={280}>
        <ComposedChart data={d.series} margin={{ top: 8, right: 12, bottom: 0, left: -12 }}>
          <CartesianGrid stroke="#262a31" vertical={false} />
          <XAxis dataKey="ts" tickFormatter={tick} minTickGap={30} {...axis} />
          <YAxis unit="°" domain={['dataMin - 1', 'dataMax + 1']} tickFormatter={(v: number) => v.toFixed(0)} {...axis} />
          <Tooltip {...tip} labelFormatter={(l) => fmtDayTime(String(l))} formatter={(v) => `${Number(v).toFixed(1)} °C`} />
          <Legend wrapperStyle={{ fontSize: 12 }} iconType="plainline" />
          <Line isAnimationActive={false} dataKey="t_in_physics" name="Indoor air, physics model" stroke="#FF5252" dot={false} strokeWidth={2} />
          <Line isAnimationActive={false} dataKey="t_in_ml" name="Indoor air, ML estimate" stroke="#64B5F6" dot={false} strokeDasharray="5 3" strokeWidth={2} />
          <Line isAnimationActive={false} dataKey="wbgt_physics" name="WBGT est, physics" stroke="#FF8A3D" dot={false} strokeWidth={1.2} />
          <Line isAnimationActive={false} dataKey="wbgt_ml" name="WBGT, ML" stroke="#81D4FA" dot={false} strokeDasharray="3 3" strokeWidth={1.2} />
        </ComposedChart>
      </ResponsiveContainer>
      <div className="mt-2 grid gap-2 text-sm sm:grid-cols-2">
        <div className="rounded-lg bg-white/[0.03] px-3 py-2"><div className="text-xs text-ink-3">Difference from the physics model in this window</div><div className="num font-semibold">{d.mae_vs_physics_window} °C (mean absolute)</div></div>
        <div className="rounded-lg bg-white/[0.03] px-3 py-2"><div className="text-xs text-ink-3">Test error recorded at training</div><div className="num font-semibold">{d.test_mae_t_in} °C</div></div>
      </div>
      <div className="mt-3"><Note>{d.label}. Both lines are estimates for a fictional building; neither is a measurement.</Note></div>
    </Panel>
  )
}

function SensorChart({ rows }: { rows: SensorReading[] }) {
  return (
    <ResponsiveContainer width="100%" height={260}>
      <ComposedChart data={rows} margin={{ top: 8, right: 12, bottom: 0, left: -12 }}>
        <CartesianGrid stroke="#262a31" vertical={false} />
        <XAxis dataKey="ts" tickFormatter={localTick} minTickGap={40} {...axis} />
        <YAxis unit="°" domain={['dataMin - 1', 'dataMax + 1']} tickFormatter={(v: number) => v.toFixed(0)} {...axis} />
        <Tooltip {...tip} labelFormatter={(l) => fmtWall(String(l))} formatter={(v) => `${Number(v).toFixed(1)} °C`} />
        <Legend wrapperStyle={{ fontSize: 12 }} iconType="plainline" />
        <Line isAnimationActive={false} dataKey="t_in" name="Air" stroke="#FF5252" dot={false} strokeWidth={2} connectNulls />
        <Line isAnimationActive={false} dataKey="t_globe" name="Globe" stroke="#FF8A3D" dot={false} strokeWidth={1.2} connectNulls />
        <Line isAnimationActive={false} dataKey="wbgt_calc" name="WBGT (calculated)" stroke="#F2C94C" dot={false} strokeWidth={1.6} connectNulls />
      </ComposedChart>
    </ResponsiveContainer>
  )
}

/** Sensor readings for a building or the KINFRA site. Real time, not the plant clock. */
export function SensorView({ devices, buildingId, site }: { devices: Device[]; buildingId?: string; site?: 'kinfra' }) {
  const [rows, setRows] = useState<SensorReading[] | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [hours, setHours] = useState(24)
  useEffect(() => {
    if (!devices.length) { setRows([]); return }
    api.sensorReadings({ building_id: buildingId, site, hours }).then((r) => setRows(r.readings)).catch((e: Error) => setErr(e.message))
  }, [buildingId, site, hours, devices.length])
  const test = rows?.some((r) => r.data_class.startsWith('TEST'))
  const real = rows?.some((r) => r.data_class.startsWith('MEASURED'))
  const last = rows?.[rows.length - 1]
  return (
    <Panel title={site ? 'Sensors at KINFRA Thumba' : 'Sensors in this building'} icon={<Radio size={16} />}
      actions={<div className="flex items-center gap-1.5">{real && <DataChip kind="measured" />}{test && <DataChip kind="test" />}
        {devices.length > 0 && <select className="field h-8 text-xs" value={hours} onChange={(e) => setHours(Number(e.target.value))} aria-label="Sensor window"><option value={6}>6 h</option><option value={24}>24 h</option><option value={168}>7 days</option></select>}</div>}>
      {err && <ErrorBox message={err} />}
      {devices.length === 0 ? (
        <div className="text-sm text-ink-2">
          <p>{site ? 'No sensors are installed at KINFRA yet, so there are no indoor measurements. Nothing is shown rather than invented data.' : 'No sensor is registered for this building.'}</p>
          <p className="mt-2 text-xs text-ink-3">An Admin can add an ESP32 device in Admin → Devices; scripts/iot has the firmware, an MQTT bridge and a test-device simulator.</p>
        </div>
      ) : (
        <>
          <ul className="mb-3 flex flex-wrap gap-3 text-xs">{devices.map((d) => <li key={d.id} className="rounded-lg bg-white/[0.03] px-2.5 py-1.5"><b>{d.id}</b> <HealthBadge d={d} />{d.is_test && <span className="ml-1 text-lv-yellow">test device</span>}</li>)}</ul>
          {!rows ? <Loading /> : rows.length === 0 ? <p className="text-sm text-ink-2">No readings in the last {hours} hours.</p> : (
            <>
              <SensorChart rows={rows} />
              {last && <p className="mt-2 text-xs text-ink-2">Latest {fmtWall(last.ts)}: air {c1(last.t_in)} °C · humidity {last.rh_in ?? '–'} % · globe {c1(last.t_globe)} °C · WBGT (calculated) {c1(last.wbgt_calc)} °C · <b>{last.data_class}</b>{last.flags.length ? ` · ${last.flags.join('; ')}` : ''}</p>}
            </>
          )}
          <div className="mt-3"><Note>Sensor readings use real time; the demo estate runs on a simulated plant clock, so the two are shown separately. WBGT from a sensor is calculated from air, humidity and globe temperature, not measured by a certified WBGT meter.</Note></div>
        </>
      )}
    </Panel>
  )
}

const ROOFS = [['metal_bare', 'Bare metal sheet'], ['metal_painted_dark', 'Metal, dark paint'], ['metal_cool_coated', 'Metal, cool white coating'],
  ['metal_insulated', 'Metal with insulation'], ['asbestos_cement', 'Fibre-cement sheet'], ['rcc_slab', 'Concrete (RCC) slab']]

/** KINFRA real-data mode: real weather + physics/ML estimate for a hypothetical shed + KINFRA sensors. */
export function KinfraSenseView() {
  const [source, setSource] = useState<'live' | 'sample'>('live')
  const [roof, setRoof] = useState('metal_bare')
  const [ach, setAch] = useState(6)
  const [mach, setMach] = useState(15)
  const [d, setD] = useState<KinfraSense | null>(null)
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => {
    setErr(null)
    const t = setTimeout(() => api.kinfraSense({ source, roof_type: roof, ach, machine_w_m2: mach }).then(setD).catch((e: Error) => setErr(e.message)), 250)
    return () => clearTimeout(t)
  }, [source, roof, ach, mach])
  const days = useMemo(() => {
    if (!d?.series) return []
    const by: Record<string, { day: string; out: number; tin: number; wb: number }> = {}
    for (const s of d.series) {
      const k = s.ts.slice(0, 10)
      by[k] = { day: k, out: Math.max(by[k]?.out ?? -99, s.t_out), tin: Math.max(by[k]?.tin ?? -99, s.t_in_est), wb: Math.max(by[k]?.wb ?? -99, s.wbgt_est) }
    }
    return Object.values(by)
  }, [d])
  return (
    <div className="space-y-4">
      <Panel title="KINFRA Thumba: real weather, estimated shed conditions" icon={<Factory size={16} />}
        actions={<div className="flex flex-wrap items-center gap-1.5">{d?.weather.is_live ? <DataChip kind="real" /> : d?.available ? <DataChip kind="sample" /> : null}<DataChip kind="hypothetical" />{d?.ml?.available && <DataChip kind="ml" />}</div>}>
        <div className="flex flex-wrap items-end gap-3 text-sm">
          <div className="flex rounded-lg border border-line-2 p-0.5">
            {(['live', 'sample'] as const).map((s) => <button key={s} onClick={() => setSource(s)} className={`rounded-md px-3 py-1.5 ${source === s ? 'bg-brand text-white' : 'text-ink-2'}`}>{s === 'live' ? 'Live weather' : 'Sample weather'}</button>)}
          </div>
          <label className="block"><span className="mb-1 block text-xs text-ink-2">Hypothetical shed: roof</span>
            <select id="k-roof" className="field" value={roof} onChange={(e) => setRoof(e.target.value)}>{ROOFS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
          <label className="block"><span className="mb-1 block text-xs text-ink-2">Ventilation: {ach} air changes/h</span><input type="range" min={1} max={20} step={0.5} value={ach} onChange={(e) => setAch(Number(e.target.value))} /></label>
          <label className="block"><span className="mb-1 block text-xs text-ink-2">Machine heat: {mach} W/m²</span><input type="range" min={0} max={60} step={1} value={mach} onChange={(e) => setMach(Number(e.target.value))} /></label>
        </div>
        {err && <div className="mt-3"><ErrorBox message={err} /></div>}
        {!d ? <Loading /> : !d.available ? (
          <div className="mt-4 rounded-xl border border-line p-4 text-sm">
            <div className="flex items-center gap-2 font-medium"><CloudSun size={16} />No estimate: live weather is not available</div>
            <p className="mt-1 text-ink-2">{d.weather.error}</p>
            <p className="mt-1 text-ink-2">{d.message}</p>
            <button className="btn mt-3" onClick={() => setSource('sample')}>Use the labelled sample weather</button>
          </div>
        ) : (
          <>
            <ResponsiveContainer width="100%" height={300}>
              <ComposedChart data={d.series} margin={{ top: 12, right: 12, bottom: 0, left: -12 }}>
                <CartesianGrid stroke="#262a31" vertical={false} />
                <XAxis dataKey="ts" tickFormatter={tick} minTickGap={30} {...axis} />
                <YAxis unit="°" domain={['dataMin - 1', 'dataMax + 1']} tickFormatter={(v: number) => v.toFixed(0)} {...axis} />
                <Tooltip {...tip} labelFormatter={(l) => `${fmtDateTime(String(l))} IST`} formatter={(v) => `${Number(v).toFixed(1)} °C`} />
                <Legend wrapperStyle={{ fontSize: 12 }} iconType="plainline" />
                <Line isAnimationActive={false} dataKey="t_out" name={d.weather.is_live ? 'Outdoor air (Open-Meteo)' : 'Outdoor air (SAMPLE)'} stroke="#4FC3F7" dot={false} strokeWidth={1.6} />
                <Line isAnimationActive={false} dataKey="t_in_est" name="Indoor air, physics estimate" stroke="#FF5252" dot={false} strokeWidth={2} />
                {d.ml?.available && <Line isAnimationActive={false} dataKey="t_in_ml" name="Indoor air, ML estimate" stroke="#64B5F6" dot={false} strokeDasharray="5 3" strokeWidth={1.6} />}
                <Line isAnimationActive={false} dataKey="wbgt_est" name="WBGT estimate" stroke="#F2C94C" dot={false} strokeWidth={1.4} />
              </ComposedChart>
            </ResponsiveContainer>
            <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-7">
              {days.map((x) => (
                <div key={x.day} className="rounded-lg bg-white/[0.03] px-2.5 py-2 text-xs">
                  <div className="text-ink-3">{fmtDayLabel(x.day)}</div>
                  <div className="num">out {x.out.toFixed(1)}° · in {x.tin.toFixed(1)}°</div>
                  <div className="num text-lv-yellow">WBGT est {x.wb.toFixed(1)}°</div>
                </div>))}
            </div>
            <ul className="mt-3 space-y-1 text-xs text-ink-2">
              <li><Thermometer size={12} className="mr-1 inline" />{d.labels?.t_out}{d.weather.fetched_at && `, fetched ${fmtWall(d.weather.fetched_at)}`}{d.weather.is_live && d.weather.freshness && ` (${d.weather.freshness.current.state})`}{d.weather.interpolated_values ? `; ${d.weather.interpolated_values} missing values interpolated` : ''}.</li>
              <li>{d.labels?.t_in_est}.</li>
              <li>{d.ml?.available ? `${d.ml.label}: ${d.ml.model}, test error ${d.ml.test_mae_t_in} °C.` : `ML estimate not shown: ${d.ml?.reason}.`}</li>
            </ul>
          </>
        )}
      </Panel>
      <SensorView devices={d?.devices ?? []} site="kinfra" />
    </div>
  )
}


/** ORNL reference experiment: measured indoor temperature in one ORNL office building vs the empirical model,
 *  on the held-back test period. Deliberately separate from the demo building above. */
export function OrnlView() {
  const { isAdmin } = useAuth()
  const [scenario, setScenario] = useState('FF_Cooling')
  const [zone, setZone] = useState('Room_104')
  const [d, setD] = useState<OrnlEvaluation | null>(null)
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => { setErr(null); api.ornlEvaluation(scenario, zone).then(setD).catch((e: Error) => setErr(e.message)) }, [scenario, zone])
  if (err && !d) return (
    <Panel title="ORNL reference experiment" icon={<BrainCircuit size={16} />}>
      <p className="text-sm text-ink-2">{err}</p>
      {isAdmin && <Link className="btn mt-3" to="/admin?tab=ml">Open ML models</Link>}
    </Panel>
  )
  if (!d) return <Panel><Loading label="Loading the ORNL test period…" /></Panel>
  const names: Record<string, string> = { Base: 'baseline HVAC', FF: 'free-floating, HVAC off', SB: 'setback', Pre: 'pre-heating' }
  return (
    <Panel title={`ORNL reference · ${d.model}`} icon={<BrainCircuit size={16} />} actions={<DataChip kind="reference" />}>
      <div className="mb-3 rounded-lg border border-lv-yellow/40 bg-lv-yellow/[0.06] p-2.5 text-xs text-ink-2">
        <b className="text-lv-yellow">Not this building and not KINFRA.</b> Measured indoor air in one two-storey office building at Oak Ridge National Laboratory (Tennessee, USA),
        compared with HeatShed's empirical model on a test period it never trained on. It shows how well the method works on real measurements; it does not predict any factory.
      </div>
      <div className="mb-3 flex flex-wrap items-center gap-2 text-sm">
        <select className="field h-9" value={scenario} onChange={(e) => setScenario(e.target.value)} aria-label="HVAC scenario">
          {d.options.scenarios.map((s) => <option key={s} value={s}>{s.replace('_', ' ')} ({names[s.split('_')[0]]})</option>)}</select>
        <select className="field h-9" value={zone} onChange={(e) => setZone(e.target.value)} aria-label="Zone">
          {d.options.zones.map((z) => <option key={z} value={z}>{z.replace('_', ' ')}{['Room_104', 'Room_205'].includes(z) ? ' (never seen in training)' : ''}</option>)}</select>
        <span className="text-xs text-ink-3">MAE here {d.mae ?? '—'} °C · overall test {d.test_mae} °C · held-out zones {d.zone_holdout_mae ?? '—'} °C · {d.status}</span>
      </div>
      <ResponsiveContainer width="100%" height={280}>
        <ComposedChart data={d.series} margin={{ top: 8, right: 12, bottom: 0, left: -12 }}>
          <CartesianGrid stroke="#262a31" vertical={false} />
          <XAxis dataKey="ts" tickFormatter={(t: string) => fmtDateTime(t).slice(0, 5) + ' ' + t.slice(11, 16)} minTickGap={40} {...axis} />
          <YAxis unit="°" domain={['dataMin - 1', 'dataMax + 1']} tickFormatter={(v: number) => v.toFixed(0)} {...axis} />
          <Tooltip {...tip} formatter={(v) => `${Number(v).toFixed(1)} °C`} />
          <Legend wrapperStyle={{ fontSize: 12 }} iconType="plainline" />
          <Line isAnimationActive={false} dataKey="measured" name="Measured indoor air (ORNL sensor)" stroke="#3DBE7A" dot={false} strokeWidth={2} />
          <Line isAnimationActive={false} dataKey="predicted" name="Empirical model" stroke="#64B5F6" dot={false} strokeWidth={1.6} strokeDasharray="5 3" />
          <Line isAnimationActive={false} dataKey="t_out" name="Outdoor air (measured)" stroke="#8B93A7" dot={false} strokeWidth={1} />
        </ComposedChart>
      </ResponsiveContainer>
      <div className="mt-3"><Note>{d.statements.join(' ')} Source: {d.citation}</Note></div>
    </Panel>
  )
}
