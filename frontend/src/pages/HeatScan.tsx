import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Database, Factory, Layers, Satellite, TriangleAlert } from 'lucide-react'
import { api } from '../lib/api'
import type { SatObservation, SatPixel } from '../lib/types'
import { useSim } from '../lib/sim'
import { c1, fmtDate, LEVELS } from '../lib/format'
import { EstateMap, type MapMode } from '../components/EstateMap'
import { KinfraMap } from '../components/KinfraMap'
import { DataChip, ErrorBox, LevelBadge, Note, PageHeader, Panel } from '../components/ui'
import { priorityList } from './Overview'

type Site = 'demo' | 'kinfra'

export default function HeatScan() {
  const { buildings, selectedId, setSelectedId } = useSim()
  const [params, setParams] = useSearchParams()
  const site = (params.get('site') === 'kinfra' ? 'kinfra' : 'demo') as Site
  const workload = params.get('workload') ?? 'all'
  const roof = params.get('roof') ?? 'all'
  const minLevel = Number(params.get('minLevel') ?? 0) || 0
  const exact = params.get('level')
  const setP = (k: string, v: string | null) => {
    const n = new URLSearchParams(params)
    if (v && v !== 'all' && v !== '0' && !(k === 'site' && v === 'demo')) n.set(k, v); else n.delete(k)
    setParams(n, { replace: true })
  }
  const setSite = (v: Site) => setP('site', v)
  const setWorkload = (v: string) => setP('workload', v)
  const setRoof = (v: string) => setP('roof', v)
  const setMinLevel = (v: number) => { const n = new URLSearchParams(params); n.delete('level'); if (v) n.set('minLevel', String(v)); else n.delete('minLevel'); setParams(n, { replace: true }) }
  const [mode, setMode] = useState<MapMode>('peak')
  const roofs = useMemo(() => [...new Map(buildings.map((b) => [b.roof_type, b.roof_label])).entries()], [buildings])
  const keep = (b: (typeof buildings)[number]) =>
    (workload === 'all' || b.workload_class === workload) && (roof === 'all' || b.roof_type === roof) && b.current.level >= minLevel && (exact == null || b.current.level === Number(exact))
  const ranked = priorityList(buildings).filter(({ b }) => keep(b))
  const sel = buildings.find((b) => b.id === selectedId)

  return (
    <div>
      <PageHeader title="HeatScan" subtitle="Screen the estate for heat-exposed buildings, then pick one to investigate."
        actions={
          <div className="flex rounded-lg border border-line-2 p-0.5 text-sm">
            {([['demo', 'Demo estate (fictional)'], ['kinfra', 'KINFRA Thumba (provisional)']] as [Site, string][]).map(([k, l]) => (
              <button key={k} onClick={() => setSite(k)} className={`rounded-md px-3 py-1.5 ${site === k ? 'bg-brand text-white' : 'text-ink-2 hover:text-ink'}`}>{l}</button>
            ))}
          </div>} />

      {site === 'kinfra' ? (
        <KinfraPanel />
      ) : (
        <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1fr)_360px]">
          <Panel title="Fictional demo estate" icon={<Layers size={16} />} bodyClass="p-3"
            actions={
              <div className="flex flex-wrap items-center gap-2">
                <div className="flex rounded-lg border border-line-2 p-0.5 text-xs">
                  {(['peak', 'level'] as MapMode[]).map((m) => (
                    <button key={m} onClick={() => setMode(m)} className={`rounded-md px-2.5 py-1 ${mode === m ? 'bg-brand text-white' : 'text-ink-2 hover:text-ink'}`}>
                      {m === 'peak' ? 'Modelled heat (today)' : 'Risk level now'}
                    </button>
                  ))}
                </div>
                <button className="btn h-7 text-xs" onClick={() => setSite('kinfra')} title="Satellite data exists only for the real KINFRA site, not the fictional estate"><Satellite size={13} />Satellite LST (KINFRA)</button>
              </div>}>
            <div className="mb-3 flex flex-wrap gap-2">
              <select className="field" value={workload} onChange={(e) => setWorkload(e.target.value)} aria-label="Workload">
                <option value="all">All workloads</option><option value="light">Light work</option><option value="moderate">Moderate work</option><option value="heavy">Heavy work</option>
              </select>
              <select className="field" value={roof} onChange={(e) => setRoof(e.target.value)} aria-label="Roof type">
                <option value="all">All roof types</option>{roofs.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
              </select>
              <select className="field" value={minLevel} onChange={(e) => setMinLevel(Number(e.target.value))} aria-label="Minimum level">
                {LEVELS.map((l) => <option key={l.level} value={l.level}>{l.level === 0 ? 'Any risk level' : `${l.label} or worse`}</option>)}
              </select>
              {exact != null && <button className="btn h-9 text-xs" onClick={() => setP('level', null)}>Only {LEVELS[Number(exact)]?.label} ✕</button>}
            </div>
            <EstateMap buildings={buildings} selectedId={selectedId} onSelect={setSelectedId} mode={mode} height="min(62vh, 560px)" isDimmed={(b) => !keep(b)} />
          </Panel>
          <div className="space-y-4">
            {sel && (
              <Panel title={`${sel.id} building profile`} actions={<LevelBadge level={sel.current.level} />}>
                <div className="mb-2 text-sm font-medium">{sel.name}</div>
                <dl className="grid grid-cols-2 gap-x-3 gap-y-2 text-sm">
                  {[['Use', sel.use_type], ['Floor area', `${sel.floor_area_m2.toLocaleString('en-IN')} m²`], ['Height', `${sel.height_m} m`],
                    ['Roof', sel.roof_label], ['Ventilation', `${sel.ach} air changes/h`], ['Machine heat', `${sel.machine_w_m2} W/m²`],
                    ['Workers', String(sel.workers)], ['Workload', sel.workload_class],
                    ['Peak WBGT today', `${c1(sel.current.today_peak_wbgt_est)} °C`], ['Peak indoor today', `${c1(sel.current.today_peak_t_in)} °C`]].map(([k, v]) => (
                    <div key={k} className="min-w-0"><dt className="text-xs text-ink-3">{k}</dt><dd className="num truncate">{v}</dd></div>
                  ))}
                </dl>
                <div className="mt-3 flex gap-1.5"><DataChip kind="synthetic" /><DataChip kind="simulated" /></div>
              </Panel>
            )}
            <Panel title={`Screening rank (${ranked.length})`} bodyClass="p-2">
              <ol className="max-h-[420px] space-y-0.5 overflow-auto">
                {ranked.map(({ b, margin }, i) => (
                  <li key={b.id}>
                    <button onClick={() => setSelectedId(b.id)} className={`flex w-full items-center gap-3 rounded-lg px-2.5 py-2 text-left text-sm hover:bg-white/5 ${b.id === selectedId ? 'bg-white/[0.06]' : ''}`}>
                      <span className="num w-5 text-xs text-ink-3">{i + 1}</span>
                      <span className="min-w-0 flex-1"><span className="block truncate">{b.name}</span>
                        <span className="num text-xs text-ink-2">{c1(b.current.today_peak_wbgt_est)} °C peak · {margin >= 0 ? '+' : ''}{margin.toFixed(1)} vs orange</span></span>
                      <LevelBadge level={b.current.level} size="sm" />
                    </button>
                  </li>
                ))}
                {ranked.length === 0 && <li className="p-3 text-sm text-ink-3">No buildings match these filters.</li>}
              </ol>
            </Panel>
          </div>
        </div>
      )}
    </div>
  )
}

function KinfraPanel() {
  const [obs, setObs] = useState<SatObservation[] | null>(null)
  const [url, setUrl] = useState<string | null>(null)
  const [showSat, setShowSat] = useState(true)
  const [showBuildings, setShowBuildings] = useState(true)
  const [opacity, setOpacity] = useState(0.8)
  const [px, setPx] = useState<(SatPixel & { lat: number; lon: number }) | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const o = obs?.[0] ?? null
  useEffect(() => { api.satObservations().then(setObs).catch((e: Error) => setErr(e.message)) }, [])
  useEffect(() => {
    if (!o) return
    let u: string | null = null
    api.satImage(o.id).then((x) => { u = x; setUrl(x) }).catch((e: Error) => setErr(e.message))
    return () => { if (u) URL.revokeObjectURL(u) }
  }, [o])
  async function probe(lat: number, lon: number) {
    if (!o || !showSat) return
    try { setPx({ ...(await api.satPixel(o.id, lat, lon)), lat, lon }) } catch (e) { setErr((e as Error).message) }
  }
  const pxLabel = px ? (!px.inside ? 'Outside image' : px.value_c != null ? `${px.value_c.toFixed(1)} °C surface` : 'Masked pixel') : ''
  return (
    <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1fr)_360px]">
      <Panel title="KINFRA Small Industries Park area, Thumba" icon={<Factory size={16} />} bodyClass="p-3"
        actions={<div className="flex flex-wrap items-center gap-1.5"><DataChip kind="osm" /><DataChip kind="provisional" />{o && showSat && <DataChip kind="satellite" />}</div>}>
        <div className="mb-3 flex flex-wrap items-center gap-3 text-sm">
          <label className="flex items-center gap-1.5"><input type="checkbox" checked={showBuildings} onChange={(e) => setShowBuildings(e.target.checked)} />Candidate buildings</label>
          <label className="flex items-center gap-1.5"><input type="checkbox" checked={showSat} disabled={!o} onChange={(e) => { setShowSat(e.target.checked); setPx(null) }} />Landsat surface temperature</label>
          {o && showSat && <label className="flex items-center gap-2 text-xs text-ink-2">Opacity<input type="range" min={0.2} max={1} step={0.05} value={opacity} onChange={(e) => setOpacity(Number(e.target.value))} /></label>}
          {o && showSat && <span className="text-xs text-ink-3">Click the map to inspect a pixel</span>}
        </div>
        <KinfraMap height="min(66vh, 600px)" showBuildings={showBuildings} sat={o && showSat ? { obs: o, url, opacity } : null}
          onMapClick={probe} probe={px ? { lat: px.lat, lon: px.lon, label: pxLabel } : null} />
      </Panel>
      <div className="space-y-4">
        {err && <ErrorBox message={err} />}
        <Panel title="Landsat surface temperature" icon={<Satellite size={16} />}
          actions={o ? <span className="rounded-md bg-sky-400/10 px-2 py-0.5 text-[10.5px] font-semibold tracking-wide text-sky-300">REAL SATELLITE DATA</span> : undefined}>
          {!obs && !err && <p className="text-sm text-ink-3">Loading…</p>}
          {obs && !o && <p className="text-sm text-ink-2">No Landsat file has been ingested. Put a GeoTIFF in data/raw/landsat and ask an Admin to run ingestion.</p>}
          {o && <>
            {!o.usable_for_campus && (
              <div className="mb-3 flex gap-2 rounded-lg border border-lv-orange/40 bg-lv-orange/10 px-3 py-2 text-xs text-lv-orange">
                <TriangleAlert size={15} className="mt-0.5 shrink-0" />
                <span><b>Not usable for the campus.</b> {o.campus.pixels_touching} pixels touch the provisional campus and {o.campus.valid_pixels_touching} of them have a valid value. The valid pixels in this scene are over the sea. Use the corrected Earth Engine export to pick a clearer scene.</span>
              </div>
            )}
            <dl className="grid grid-cols-2 gap-x-3 gap-y-2 text-sm">
              {[['Satellite', o.satellite ?? 'Not stated'], ['Date', o.acquisition_date ? fmtDate(o.acquisition_date) : 'Not stated'], ['Pixel size', `~${Math.round(o.res_m)} m`],
                ['Scene cloud', o.scene_cloud_cover != null ? `${o.scene_cloud_cover}%` : 'Not stated'], ['Valid pixels', `${o.valid_pixels} of ${o.total_pixels}`],
                ['CRS', o.crs], ['Min / max', o.stats ? `${o.stats.min_c.toFixed(2)} / ${o.stats.max_c.toFixed(2)} °C` : '–'],
                ['Mean / median', o.stats ? `${o.stats.mean_c.toFixed(2)} / ${o.stats.median_c.toFixed(2)} °C` : '–'],
                ['Campus coverage', `${o.campus.valid_pixels_touching ?? 0} of ${o.campus.pixels_touching ?? 0} touching pixels valid`],
                ['Building-level use', `Not reliable: one ~${Math.round(o.res_m)} m pixel spans several sheds`]].map(([k, v]) => (
                <div key={k} className={`min-w-0 ${String(k).startsWith('Campus') || String(k).startsWith('Building') ? 'col-span-2' : ''}`}><dt className="text-xs text-ink-3">{k}</dt>
                  <dd className={String(k).startsWith('Building') ? 'text-lv-yellow' : 'num truncate'} title={String(v)}>{v}</dd></div>
              ))}
            </dl>
            {px && (
              <div className="mt-3 rounded-lg bg-white/[0.04] px-3 py-2 text-sm">
                <div className="text-xs text-ink-3">Pixel at {px.lat.toFixed(5)}, {px.lon.toFixed(5)}</div>
                {!px.inside ? <div>Outside the satellite image.</div> : px.value_c != null
                  ? <div><span className="num text-lg font-semibold">{px.value_c.toFixed(2)} °C</span> <span className="text-xs text-ink-2">land-surface temperature of a ~{Math.round(px.pixel_size_m ?? 100)} m square, {px.acquisition_date}</span></div>
                  : <div className="text-ink-2">{px.reason}</div>}
              </div>
            )}
            <ul className="mt-3 list-disc space-y-1 pl-4 text-xs text-ink-2">{o.caveats.map((c) => <li key={c}>{c}</li>)}</ul>
            <p className="mt-2 text-[11px] break-all text-ink-3">{o.file_name} · SHA-256 {o.sha256.slice(0, 12)}… · raw file unchanged · {o.source}</p>
          </>}
        </Panel>
        <Panel title="What the building layer is" icon={<Database size={16} />}>
          <ul className="space-y-2 text-sm text-ink-2">
            <li><b className="text-ink">Campus outline:</b> OpenStreetMap area tagged "Kinfra International Apparel Parks" (105.7 acres), used as the shared KINFRA Thumba campus. Not an official boundary.</li>
            <li><b className="text-ink">224 candidate buildings</b> inside it; park unknown for all of them.</li>
            <li><b className="text-ink">Softland India Ltd</b> (Plot 14A) is the anchor; its building is unconfirmed.</li>
          </ul>
          <div className="mt-3"><Note>Satellite values are never turned into alerts or indoor temperatures.</Note></div>
        </Panel>
      </div>
    </div>
  )
}
