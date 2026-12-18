import { useMemo } from 'react'
import L from 'leaflet'
import { MapContainer, Marker, Polygon, Rectangle, Tooltip, useMapEvents } from 'react-leaflet'
import type { LatLngBoundsExpression, LatLngExpression } from 'leaflet'
import type { Building } from '../lib/types'
import { c1, heatColor, levelInfo, LEVELS } from '../lib/format'

export type MapMode = 'level' | 'peak'

// Fictional estate plan in local metres: lat = y (north), lng = x (east).
const BOUNDS: LatLngBoundsExpression = [[-18, -18], [195, 253]]
const ROADS: [number, number, number, number][] = [
  [-12, 36, 247, 43], [-12, 86, 247, 93], [-12, 127, 247, 138], [-12, -12, -4, 190],
]

function fill(b: Building, mode: MapMode) {
  if (mode === 'peak') return heatColor(b.current.today_peak_wbgt_est ?? b.current.reading?.wbgt_est ?? 26, 27, 36)
  return levelInfo(b.current.level).color
}

function PlanClick({ onPick }: { onPick?: (x: number, y: number) => void }) {
  useMapEvents({ click: (e) => onPick?.(Math.round(e.latlng.lng), Math.round(e.latlng.lat)) })
  return null
}

export type Ghost = { x: number; y: number; w: number; d: number; ok: boolean }

export function EstateMap({ buildings, selectedId, onSelect, mode = 'level', height = 460, isDimmed, rank, onPlanClick, ghost, plan }: {
  buildings: Building[]; selectedId?: string; onSelect?: (id: string) => void; mode?: MapMode
  height?: number | string; isDimmed?: (b: Building) => boolean; rank?: Record<string, number>
  onPlanClick?: (x: number, y: number) => void; ghost?: Ghost | null; plan?: { width_m: number; depth_m: number }
}) {
  const labels = useMemo(() => Object.fromEntries(buildings.map((b) => [b.id,
    L.divIcon({ className: '', html: `<div class="hs-id">${b.id}</div>`, iconSize: [44, 16], iconAnchor: [22, 8] })])), [buildings])
  return (
    <div className="relative overflow-hidden rounded-xl border border-line" style={{ height }}>
      <style>{`.hs-id{color:#fff;font:600 11px var(--font-sans);text-align:center;text-shadow:0 1px 3px #000;pointer-events:none}`}</style>
      <MapContainer crs={L.CRS.Simple} bounds={plan ? [[-10, -10], [plan.depth_m + 10, plan.width_m + 10]] : BOUNDS} minZoom={-1} maxZoom={3} zoomSnap={0.25}
        attributionControl={false} style={{ height: '100%', width: '100%', background:
          'radial-gradient(circle at 30% 20%, #1a1d22, #121417 70%)' }}>
        <Rectangle bounds={plan ? [[0, 0], [plan.depth_m, plan.width_m]] : [[-14, -14], [190, 249]]} pathOptions={{ color: plan ? '#5a606b' : '#3a3f48', weight: 1, dashArray: '6 6', fill: false }} interactive={false} />
        {ROADS.map(([x0, y0, x1, y1], i) => (
          <Rectangle key={i} bounds={[[y0, x0], [y1, x1]]} pathOptions={{ stroke: false, fillColor: '#1f2228', fillOpacity: 1 }} interactive={false} />
        ))}
        {buildings.map((b) => {
          const pos = b.footprint.coordinates[0].map(([x, y]) => [y, x] as LatLngExpression)
          const sel = b.id === selectedId
          const dim = isDimmed?.(b)
          const r = b.current.reading
          return (
            <Polygon key={`${b.id}-${mode}`} positions={pos}
              pathOptions={{ color: sel ? '#ffffff' : '#0d0e10', weight: sel ? 3 : 1.2, fillColor: fill(b, mode),
                fillOpacity: dim ? 0.12 : sel ? 0.95 : 0.78 }}
              eventHandlers={{ click: () => onSelect?.(b.id) }}>
              <Tooltip sticky className="hs-tip">
                <div className="font-semibold">{b.name}</div>
                <div className="text-[11px] opacity-80">{b.roof_label} · {b.workload_class} work</div>
                <div className="mt-1">{levelInfo(b.current.level).label} · WBGT est {c1(r?.wbgt_est)} °C · indoor {c1(r?.t_in)} °C</div>
                <div className="text-[11px] opacity-80">Today's peak WBGT est {c1(b.current.today_peak_wbgt_est)} °C{rank?.[b.id] ? ` · rank #${rank[b.id]}` : ''}</div>
                <div className="text-[10px] opacity-60">Simulated values · fictional building</div>
              </Tooltip>
            </Polygon>
          )
        })}
        {ghost && <Rectangle bounds={[[ghost.y, ghost.x], [ghost.y + ghost.d, ghost.x + ghost.w]]} interactive={false}
          pathOptions={{ color: ghost.ok ? '#3DBE7A' : '#FF4D4D', weight: 2, dashArray: '5 4', fillColor: ghost.ok ? '#3DBE7A' : '#FF4D4D', fillOpacity: 0.25 }} />}
        {onPlanClick && <PlanClick onPick={onPlanClick} />}
        {buildings.map((b) => (
          <Marker key={`l-${b.id}`} position={[b.centroid_y, b.centroid_x]} icon={labels[b.id]} interactive={false} />
        ))}
      </MapContainer>
      {plan ? (
        <div className="glass pointer-events-none absolute right-2 bottom-2 z-[500] px-2 py-1 text-[10px] text-ink-3">Plan {plan.width_m} × {plan.depth_m} m · fictional</div>
      ) : <div className="glass pointer-events-none absolute bottom-3 left-3 z-[500] px-3 py-2 text-[11px] text-ink-2">
        {mode === 'level' ? (
          <div className="flex flex-wrap gap-x-3 gap-y-1">
            {LEVELS.map((l) => <span key={l.level} className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: l.color }} />{l.label}</span>)}
          </div>
        ) : (
          <div className="flex items-center gap-2">
            <span>27</span>
            <span className="h-2 w-28 rounded" style={{ background: `linear-gradient(90deg, ${[27, 29, 31, 33, 35, 36].map((v) => heatColor(v, 27, 36)).join(',')})` }} />
            <span>36 °C WBGT est (today's peak)</span>
          </div>
        )}
        <div className="mt-1 text-[10px] text-ink-3">Fictional estate plan · local metres · simulated heat</div>
      </div>}
    </div>
  )
}
