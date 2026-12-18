import { useEffect, useState } from 'react'
import { CircleMarker, GeoJSON, ImageOverlay, MapContainer, Rectangle, TileLayer, Tooltip, useMapEvents } from 'react-leaflet'
import type { Layer, PathOptions } from 'leaflet'
import type { SatObservation } from '../lib/types'
import { api } from '../lib/api'
import { ErrorBox, Loading } from './ui'

type FC = GeoJSON.FeatureCollection & { metadata: Record<string, unknown> }

function style(f?: GeoJSON.Feature): PathOptions {
  const p = (f?.properties ?? {}) as Record<string, unknown>
  if (p.layer === 'campus_boundary') return { color: '#FF5252', weight: 2.5, dashArray: '8 6', fillColor: '#E53935', fillOpacity: 0.06 }
  if (p.probable_softland_building) return { color: '#fff', weight: 2, fillColor: '#FF5252', fillOpacity: 0.9 }
  if (p.possible_softland_building) return { color: '#FFB4A8', weight: 1, fillColor: '#E53935', fillOpacity: 0.55 }
  return { color: '#c9ccd2', weight: 0.6, fillColor: '#9aa0a8', fillOpacity: 0.45 }
}

function bind(f: GeoJSON.Feature, layer: Layer) {
  const p = (f.properties ?? {}) as Record<string, string | number | boolean | null>
  const esc = (v: unknown) => String(v ?? '').replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`)
  let html = ''
  if (p.layer === 'campus_boundary') html = `<b>KINFRA Thumba campus (provisional)</b><br>${esc(p.area_acres)} acres · ${esc(p.osm_id)}<br><span style="opacity:.75">Contains the Apparel Park and the Small Industries Park.<br>Internal boundary unknown.</span>`
  else if (p.layer === 'candidate_building') html = `<b>${esc(p.heatshed_id)}</b> · candidate campus building<br>${p.osm_name ? esc(p.osm_name) + '<br>' : ''}${esc(p.footprint_area_m2)} m² · park: unknown${p.probable_softland_building ? '<br><b>Probable Softland India building (unconfirmed)</b>' : p.possible_softland_building ? '<br>Within 10 m of a Softland pin' : ''}`
  if (html) layer.bindTooltip(html, { sticky: true, className: 'hs-tip' })
}

function ClickCatcher({ onClick }: { onClick?: (lat: number, lon: number) => void }) {
  useMapEvents({ click: (e) => onClick?.(e.latlng.lat, e.latlng.lng) })
  return null
}

export interface SatLayer { obs: SatObservation; url: string | null; opacity: number }

export function KinfraMap({ height = 520, sat, showBuildings = true, onMapClick, probe }: {
  height?: number | string; sat?: SatLayer | null; showBuildings?: boolean
  onMapClick?: (lat: number, lon: number) => void; probe?: { lat: number; lon: number; label: string } | null
}) {
  const [data, setData] = useState<FC | null>(null)
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => { api.kinfra().then(setData).catch((e: Error) => setErr(e.message)) }, [])
  if (err) return <ErrorBox message={err} />
  if (!data) return <Loading label="Loading provisional KINFRA layer…" />
  const polys: GeoJSON.FeatureCollection = { ...data, features: data.features.filter((f) => f.geometry.type !== 'Point') }
  const campusOnly: GeoJSON.FeatureCollection = { ...polys, features: polys.features.filter((f) => (f.properties as Record<string, unknown>)?.layer === 'campus_boundary') }
  return (
    <div className="osm-dim relative overflow-hidden rounded-xl border border-line" style={{ height }}>
      <MapContainer center={[8.5537, 76.8592]} zoom={16} minZoom={14} maxZoom={19} style={{ height: '100%', width: '100%' }}>
        <TileLayer url="https://tile.openstreetmap.org/{z}/{x}/{y}.png" maxZoom={19}
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors (ODbL)' />
        {sat?.url && <ImageOverlay url={sat.url} bounds={sat.obs.image_bounds_latlon} opacity={sat.opacity} className="pixelated" />}
        {sat && <Rectangle bounds={sat.obs.bounds_latlon} pathOptions={{ color: '#4FC3F7', weight: 1, dashArray: '3 4', fill: false }} interactive={false} />}
        {showBuildings
          ? <GeoJSON data={polys} style={style} onEachFeature={bind} />
          : <GeoJSON key="campus-only" data={campusOnly} style={style} onEachFeature={bind} />}
        {probe && <CircleMarker center={[probe.lat, probe.lon]} radius={6} pathOptions={{ color: '#fff', weight: 2, fillColor: '#4FC3F7', fillOpacity: 1 }}>
          <Tooltip permanent direction="top" offset={[0, -6]} className="hs-tip">{probe.label}</Tooltip></CircleMarker>}
        <ClickCatcher onClick={onMapClick} />
      </MapContainer>
      <div className="glass pointer-events-none absolute right-3 bottom-8 z-[500] max-w-xs px-3 py-2 text-[11px] leading-relaxed text-ink-2">
        <div className="font-semibold text-amber-300">PROVISIONAL · not an official boundary</div>
        <div className="mt-1 flex items-center gap-2"><span className="h-0 w-5 border-t-2 border-dashed border-hi" />KINFRA Thumba campus (OSM outline)</div>
        <div className="flex items-center gap-2"><span className="h-2.5 w-2.5 rounded-sm bg-[#9aa0a8]" />Candidate campus building (park unknown)</div>
        <div className="flex items-center gap-2"><span className="h-2.5 w-2.5 rounded-sm bg-hi ring-1 ring-white" />Probable Softland India (Small Industries Park)</div>
        {sat && <>
          <div className="mt-1.5 font-semibold text-sky-300">REAL SATELLITE DATA · Landsat LST, ~{Math.round(sat.obs.res_m)} m pixels</div>
          <div className="mt-1 flex items-center gap-1.5"><span className="num">{sat.obs.legend.min_c}</span>
            <span className="h-2 w-28 rounded" style={{ background: `linear-gradient(90deg, ${sat.obs.legend.stops.join(',')})` }} />
            <span className="num">{sat.obs.legend.max_c} °C</span></div>
          <div className="flex items-center gap-2"><span className="h-0 w-5 border-t border-dashed border-sky-300" />Satellite image extent · masked pixels transparent</div>
        </>}
      </div>
    </div>
  )
}
