import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Activity, Building2, Droplets, Flame, Gauge, Sun, Thermometer } from 'lucide-react'
import { api } from '../lib/api'
import { useSim } from '../lib/sim'
import type { Reading, SenseSource } from '../lib/types'
import { KinfraSenseView, MlView, OrnlView, SensorView } from '../components/SenseViews'
import { c1 } from '../lib/format'
import { BuildingPicker } from '../components/BuildingPicker'
import { RoofChart, TempChart, WbgtChart } from '../components/charts'
import { DataChip, ErrorBox, LevelBadge, Loading, Note, PageHeader, Panel, Stat } from '../components/ui'

export default function HeatSense() {
  const [params, setParams] = useSearchParams()
  const site = params.get('site') === 'kinfra' ? 'kinfra' : 'demo'
  const setP = (k: string, v: string | null) => { const n = new URLSearchParams(params); if (v) n.set(k, v); else n.delete(k); setParams(n, { replace: true }) }
  return (
    <div>
      <PageHeader title="HeatSense" subtitle={site === 'demo'
        ? 'Indoor conditions for the fictional demo estate: the thermal-model simulation, the ML estimate and any sensors, each labelled.'
        : 'KINFRA Thumba in real-data mode: real outdoor weather, an estimate for a shed you describe, and any sensors installed there. No KINFRA indoor data is invented.'}
        actions={<div className="flex rounded-lg border border-line-2 p-0.5 text-sm">
          <button className={`rounded-md px-3 py-1.5 ${site === 'demo' ? 'bg-brand text-white' : 'text-ink-2'}`} onClick={() => setP('site', null)}>Demo estate</button>
          <button className={`rounded-md px-3 py-1.5 ${site === 'kinfra' ? 'bg-brand text-white' : 'text-ink-2'}`} onClick={() => setP('site', 'kinfra')}>KINFRA (real data)</button>
        </div>} />
      {site === 'kinfra' ? <KinfraSenseView /> : <DemoSense source={params.get('source') ?? 'synthetic'} setSource={(v) => setP('source', v === 'synthetic' ? null : v)} />}
    </div>
  )
}

function DemoSense({ source, setSource }: { source: string; setSource: (v: string) => void }) {
  const { selectedId, buildings, version, setSelectedId } = useSim()
  const [hours, setHours] = useState(48)
  const [sources, setSources] = useState<SenseSource[]>([])
  useEffect(() => { api.senseSources(selectedId).then((r) => setSources(r.sources)).catch(() => setSources([])) }, [selectedId, version])
  const [data, setData] = useState<Reading[] | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const b = buildings.find((x) => x.id === selectedId)
  useEffect(() => {
    api.readings(selectedId, hours).then((r) => { setData(r.readings); setErr(null) }).catch((e: Error) => setErr(e.message))
  }, [selectedId, hours, version])
  const r = b?.current.reading
  const now = [...buildings].sort((x, y) => (y.current.reading?.wbgt_est ?? 0) - (x.current.reading?.wbgt_est ?? 0))

  const iot = sources.find((x) => x.id === 'iot')
  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <BuildingPicker />
        <select className="field" value={hours} onChange={(e) => setHours(Number(e.target.value))} aria-label="Time window">
          <option value={24}>Last 24 h</option><option value={48}>Last 48 h</option><option value={168}>Last 7 days</option>
        </select>
        <div className="flex flex-wrap rounded-lg border border-line-2 p-0.5 text-sm" role="tablist" aria-label="Data source">
          {(sources.length ? sources : [{ id: 'synthetic', label: 'Simulation (synthetic weather)', available: true } as SenseSource]).map((x) => (
            <button key={x.id} role="tab" aria-selected={source === x.id} onClick={() => setSource(x.id)} title={x.available ? x.data_class ?? x.label : x.reason ?? ''}
              className={`rounded-md px-3 py-1.5 ${source === x.id ? 'bg-brand text-white' : 'text-ink-2'} ${x.available ? '' : 'opacity-60'}`}>
              {x.id === 'synthetic' ? 'Simulation' : x.id === 'ml' ? 'ML estimate' : x.id === 'ornl' ? 'ORNL reference' : 'Sensors'}{!x.available && ' ·  none'}
            </button>))}
        </div>
      </div>
      {source === 'ml' && <div className="mb-4"><MlView buildingId={selectedId} hours={hours} /></div>}
      {source === 'iot' && <div className="mb-4"><SensorView devices={iot?.devices ?? []} buildingId={selectedId} /></div>}
      {source === 'ornl' && <div className="mb-4"><OrnlView /></div>}
      {source !== 'synthetic' && <p className="mb-2 text-xs text-ink-3">{source === 'ornl' ? 'Below: the simulated demo building (a different, fictional building).' : 'Below: the simulation for comparison.'}</p>}
      {err && <ErrorBox message={err} />}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <Stat label="Indoor air" value={c1(r?.t_in)} unit="°C" chip={<Thermometer size={15} className="text-brand" />} sub="Simulated" />
        <Stat label="WBGT (est)" value={c1(r?.wbgt_est)} unit="°C" chip={b && <LevelBadge level={b.current.level} size="sm" />}
          sub={b ? `Orange from ${b.current.thresholds.orange.toFixed(1)} °C` : ''} />
        <Stat label="Globe (radiant)" value={c1(r?.t_globe_est)} unit="°C" chip={<Flame size={15} className="text-ink-3" />} sub="Estimate" />
        <Stat label="Roof surface" value={c1(r?.t_roof)} unit="°C" chip={<Sun size={15} className="text-ink-3" />} sub="Simulated" />
        <Stat label="Indoor humidity" value={r ? r.rh_in.toFixed(0) : '–'} unit="%" chip={<Droplets size={15} className="text-ink-3" />} sub="Simulated" />
        <Stat label="Outdoor air" value={c1(r?.t_out)} unit="°C" chip={<Gauge size={15} className="text-ink-3" />} sub="Synthetic weather" />
      </div>
      <div className="mt-4 grid gap-4 xl:grid-cols-[minmax(0,1fr)_340px]">
        <div className="space-y-4">
          <Panel title="Indoor vs outdoor temperature" icon={<Thermometer size={16} />} actions={<DataChip kind="simulated" />}>
            {data ? <TempChart data={data} /> : <Loading />}
          </Panel>
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <Panel title="Heat stress (WBGT est)" icon={<Activity size={16} />} actions={<DataChip kind="estimate" />}>
              {data && b ? <WbgtChart data={data} th={b.current.thresholds} /> : <Loading />}
            </Panel>
            <Panel title="Roof surface and humidity" icon={<Sun size={16} />} actions={<DataChip kind="simulated" />}>
              {data ? <RoofChart data={data} height={240} /> : <Loading />}
            </Panel>
          </div>
          <Note>Model: two-node roof and indoor-air heat balance, solved every 30 s on synthetic hot-season weather. WBGT is an estimate (0.7 × natural wet bulb + 0.3 × globe), not a measurement. Assumptions: docs/assumptions/thermal_model.md.</Note>
        </div>
        <Panel title="All buildings now" icon={<Building2 size={16} />} bodyClass="p-2">
          <table className="w-full text-sm">
            <thead><tr className="text-left text-xs text-ink-3"><th className="px-2 py-1.5 font-normal">Building</th><th className="px-2 py-1.5 text-right font-normal">Indoor</th><th className="px-2 py-1.5 text-right font-normal">WBGT</th></tr></thead>
            <tbody>
              {now.map((x) => (
                <tr key={x.id} onClick={() => setSelectedId(x.id)} className={`cursor-pointer border-t border-line hover:bg-white/5 ${x.id === selectedId ? 'bg-white/[0.06]' : ''}`}>
                  <td className="px-2 py-1.5"><span className="mr-2 inline-block h-2 w-2 rounded-full" style={{ background: ['#3DBE7A', '#F2C94C', '#FF8A3D', '#FF4D4D'][x.current.level] }} />{x.id} <span className="text-xs text-ink-3">{x.use_type}</span></td>
                  <td className="num px-2 py-1.5 text-right">{c1(x.current.reading?.t_in)}</td>
                  <td className="num px-2 py-1.5 text-right font-medium">{c1(x.current.reading?.wbgt_est)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
      </div>
    </div>
  )
}
