import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Activity, ArrowUpRight, Building2, Flame, Map as MapIcon, Siren, Sun } from 'lucide-react'
import { useSim } from '../lib/sim'
import { api } from '../lib/api'
import type { WeatherRow } from '../lib/types'
import { c1, fmtDayTime, fmtTime, LEVELS } from '../lib/format'
import { EstateMap, type MapMode } from '../components/EstateMap'
import { DataChip, LevelBadge, Note, Panel, Stat } from '../components/ui'
import { useAuth } from '../lib/auth'

export function priorityList(buildings: ReturnType<typeof useSim>['buildings']) {
  return [...buildings]
    .map((b) => ({ b, margin: (b.current.today_peak_wbgt_est ?? b.current.reading?.wbgt_est ?? 0) - b.current.thresholds.orange }))
    .sort((x, y) => y.b.current.level - x.b.current.level || y.margin - x.margin)
}

export default function Overview() {
  const { buildings, openAlerts, selectedId, setSelectedId, lastEvents, sim, version } = useSim()
  const { isAdmin } = useAuth()
  const nav = useNavigate()
  const { summary } = useSim()
  const [mode, setMode] = useState<MapMode>('level')
  const [wx, setWx] = useState<WeatherRow | null>(null)
  useEffect(() => { api.weather(1).then((r) => setWx(r.weather.at(-1) ?? null)).catch(() => setWx(null)) }, [version])

  const counts = LEVELS.map((l) => buildings.filter((b) => b.current.level === l.level).length)
  const ranked = useMemo(() => priorityList(buildings), [buildings])
  const rank = Object.fromEntries(ranked.map((r, i) => [r.b.id, i + 1]))
  const hottest = ranked.reduce((m, r) => ((r.b.current.today_peak_wbgt_est ?? 0) > (m?.b.current.today_peak_wbgt_est ?? 0) ? r : m), ranked[0])
  const needAck = openAlerts.filter((a) => a.needs_acknowledgement).length
  const sel = buildings.find((b) => b.id === selectedId)

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">{isAdmin ? 'Estate overview' : 'My buildings'}</h1>
          <p className="mt-1 text-sm text-ink-2">{sim ? `Conditions at ${fmtDayTime(sim.cursor_ts)} on the simulated clock.` : 'Connecting…'} {isAdmin ? 'Press play to watch the day unfold.' : 'You see the buildings assigned to you.'}</p>
        </div>
        <div className="flex gap-1.5"><DataChip kind="synthetic" /><DataChip kind="simulated" /></div>
      </div>

      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <Stat to="/heatscan" label={isAdmin ? 'Buildings analysed' : 'Assigned buildings'} value={buildings.length} sub="Fictional demo estate" chip={<Building2 size={15} className="text-ink-3" />} />
        <Stat to="/heatscan?minLevel=2" label="In elevated or severe heat" value={counts[2] + counts[3]} accent={counts[3] ? '#FF4D4D' : undefined}
          sub={<>{counts[3]} severe · {counts[2]} elevated · {counts[1]} caution</>} chip={<Flame size={15} className="text-brand" />} />
        <Stat to={needAck ? '/heatalert?status=open&workflow=open' : '/heatalert?status=open'} label="Active alerts" value={openAlerts.length}
          sub={needAck ? <span className="text-lv-red">{needAck} need acknowledgement</span> : summary?.escalated ? <span className="text-lv-orange">{summary.escalated} escalated</span> : 'All acknowledged'}
          chip={<Siren size={15} className="text-ink-3" />} />
        <Stat to="/heatsense" onClick={() => hottest && setSelectedId(hottest.b.id)} label="Hottest building today" value={hottest ? c1(hottest.b.current.today_peak_wbgt_est) : '–'} unit="°C WBGT est"
          sub={hottest ? `${hottest.b.name}` : ''} chip={<DataChip kind="estimate" />} />
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[300px_minmax(0,1fr)_330px]">
        <div className="order-2 space-y-4 xl:order-1">
          <Panel title="Heat-risk distribution" icon={<Activity size={16} />}>
            <div className="flex h-3 overflow-hidden rounded-full bg-white/5">
              {LEVELS.map((l, i) => counts[i] > 0 && (
                <div key={l.level} style={{ width: `${(counts[i] / Math.max(1, buildings.length)) * 100}%`, background: l.color }} title={`${l.label}: ${counts[i]}`} />
              ))}
            </div>
            <ul className="mt-3 grid grid-cols-2 gap-2 text-sm">
              {LEVELS.map((l, i) => (
                <li key={l.level}>
                  <button onClick={() => nav(`/heatscan?level=${l.level}`)} title={`Show ${l.label.toLowerCase()} buildings on HeatScan`}
                    className="flex w-full items-center justify-between rounded-lg bg-white/[0.03] px-2.5 py-1.5 hover:bg-white/[0.07]">
                    <span className="flex items-center gap-2 text-ink-2"><span className="h-2 w-2 rounded-full" style={{ background: l.color }} />{l.label}</span>
                    <span className="num font-semibold">{counts[i]}</span>
                  </button>
                </li>
              ))}
            </ul>
          </Panel>
          <Panel title="Highest priority now" icon={<Flame size={16} />} bodyClass="p-2">
            <ol className="space-y-0.5">
              {ranked.slice(0, 7).map(({ b, margin }, i) => (
                <li key={b.id}>
                  <button onClick={() => setSelectedId(b.id)}
                    className={`flex w-full items-center gap-3 rounded-lg px-2.5 py-2 text-left text-sm hover:bg-white/5 ${b.id === selectedId ? 'bg-white/[0.06]' : ''}`}>
                    <span className="num w-5 text-xs text-ink-3">{i + 1}</span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-medium">{b.id} · {b.use_type}</span>
                      <span className="num text-xs text-ink-2">peak {c1(b.current.today_peak_wbgt_est)} °C · {margin >= 0 ? `+${margin.toFixed(1)} over` : `${Math.abs(margin).toFixed(1)} below`} the Elevated threshold</span>
                    </span>
                    <LevelBadge level={b.current.level} size="sm" />
                  </button>
                </li>
              ))}
            </ol>
          </Panel>
        </div>

        <Panel className="order-1 xl:order-2" title="Estate heat map" icon={<MapIcon size={16} />} bodyClass="p-3"
          actions={
            <div className="flex rounded-lg border border-line-2 p-0.5 text-xs">
              {(['level', 'peak'] as MapMode[]).map((m) => (
                <button key={m} onClick={() => setMode(m)} className={`rounded-md px-2.5 py-1 ${mode === m ? 'bg-brand text-white' : 'text-ink-2 hover:text-ink'}`}>
                  {m === 'level' ? 'Risk level now' : "Today's peak"}
                </button>
              ))}
            </div>}>
          <EstateMap buildings={buildings} selectedId={selectedId} onSelect={setSelectedId} mode={mode} height="min(62vh, 560px)" rank={rank} />
        </Panel>

        <div className="order-3 space-y-4">
          {sel && (
            <Panel title={sel.name} icon={<Building2 size={16} />}
              actions={<LevelBadge level={sel.current.level} />}>
              <dl className="grid grid-cols-2 gap-x-3 gap-y-2 text-sm">
                {[['Indoor air', `${c1(sel.current.reading?.t_in)} °C`], ['WBGT (est)', `${c1(sel.current.reading?.wbgt_est)} °C`],
                  ['Roof surface', `${c1(sel.current.reading?.t_roof)} °C`], ['Humidity', `${sel.current.reading?.rh_in.toFixed(0) ?? '–'} %`],
                  ['Roof', sel.roof_label], ['Workload', sel.workload_class]].map(([k, v]) => (
                  <div key={k} className="min-w-0"><dt className="text-xs text-ink-3">{k}</dt><dd className="num truncate">{v}</dd></div>
                ))}
              </dl>
              <div className="mt-3 flex flex-wrap gap-2">
                <Link to="/heatsense" className="btn">Readings <ArrowUpRight size={14} /></Link>
                <Link to="/heatdiagnose" className="btn btn-primary">Why so hot? <ArrowUpRight size={14} /></Link>
              </div>
            </Panel>
          )}
          <Panel title="Alert activity" icon={<Siren size={16} />} actions={<Link to="/heatalert" className="text-xs text-hi hover:underline">All alerts</Link>} bodyClass="p-2">
            {summary?.outdoor_advisory && <Link to="/heatalert" className="mb-1 block rounded-lg bg-lv-yellow/10 px-2.5 py-2 text-xs text-lv-yellow hover:bg-lv-yellow/15">Outdoor heat advisory ({summary.outdoor_advisory.severity}) since {fmtTime(summary.outdoor_advisory.opened_ts)}</Link>}
            {lastEvents.length === 0 && openAlerts.length === 0 && <p className="p-3 text-sm text-ink-3">No open alerts. Advance the clock to see the afternoon heat build.</p>}
            <ul className="max-h-64 space-y-0.5 overflow-auto">
              {(lastEvents.length ? [...lastEvents].reverse().slice(0, 8) : []).map((e) => (
                <li key={e.id}><Link to={`/heatalert?alert=${e.alert_id}`} className="block rounded-lg px-2.5 py-2 text-sm hover:bg-white/5">
                  <div className="flex items-center justify-between gap-2"><span className="font-medium">{e.building_id}</span><span className="num text-xs text-ink-3">{fmtTime(e.ts)}</span></div>
                  <div className="text-xs text-ink-2">{e.detail}</div>
                </Link></li>
              ))}
              {!lastEvents.length && openAlerts.slice(0, 6).map((a) => (
                <li key={a.id}><Link to={`/heatalert?alert=${a.id}`} className="flex items-center justify-between gap-2 rounded-lg px-2.5 py-2 text-sm hover:bg-white/5">
                  <span><span className="font-medium">{a.building_id}</span> <span className="text-xs text-ink-3">since {fmtTime(a.opened_ts)}</span></span>
                  <LevelBadge level={a.current_level} size="sm" />
                </Link></li>
              ))}
            </ul>
          </Panel>
          <Panel title="Outdoor now" icon={<Sun size={16} />} actions={<DataChip kind="synthetic" />}>
            <div className="grid grid-cols-3 gap-2 text-center">
              {[['Air', `${c1(wx?.t_out)}°`], ['Humidity', `${wx?.rh_out.toFixed(0) ?? '–'}%`], ['Sun', `${wx?.ghi.toFixed(0) ?? '–'}`]].map(([k, v]) => (
                <div key={k} className="rounded-lg bg-white/[0.03] py-2"><div className="num text-lg font-semibold">{v}</div><div className="text-[11px] text-ink-3">{k}{k === 'Sun' ? ' W/m²' : ''}</div></div>
              ))}
            </div>
            <div className="mt-3"><Note>Demo-estate weather is synthetic (hot-season ranges for a humid coastal climate). Real KINFRA weather is on <Link to="/heatforecast" className="text-hi hover:underline">HeatForecast</Link>, kept separate.</Note></div>
          </Panel>
        </div>
      </div>
      <p className="text-center text-[11px] text-ink-3">All values on this page are simulated for a fictional estate. Alert thresholds are demo settings, not safety standards.</p>
    </div>
  )
}
