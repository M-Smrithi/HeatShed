import { useCallback, useEffect, useState } from 'react'
import { CloudSun, RefreshCw, Satellite, ThermometerSun, WifiOff } from 'lucide-react'
import { Area, CartesianGrid, ComposedChart, Legend, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import type { KinfraWeather, WeatherStatus } from '../lib/types'
import { c1, fmtWall, fmtDateTime, fmtDayLabel, fmtDate } from '../lib/format'
import { ErrorBox, Loading, Note, PageHeader, Panel } from '../components/ui'
import { useToast } from '../components/overlay'

const CLASS: Record<string, { label: string; color: string }> = {
  heatwave: { label: 'Heatwave rule met', color: '#FF4D4D' },
  hot: { label: 'Hot', color: '#FF8A3D' },
  normal: { label: 'Normal', color: '#3DBE7A' },
  unknown: { label: 'Unknown', color: '#70757E' },
}
const age = (m: number | null | undefined) => (m == null ? '' : m < 90 ? `${m} min ago` : m < 48 * 60 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} days ago`)
const wall = fmtWall

function SourceBadge({ w }: { w: KinfraWeather }) {
  if (!w.available) return <span className="rounded-md bg-white/5 px-2 py-1 text-[11px] font-semibold tracking-wide text-ink-3">NO DATA</span>
  if (!w.is_live) return <span className="rounded-md bg-[#B39DDB1f] px-2 py-1 text-[11px] font-semibold tracking-wide text-[#B39DDB]">SAMPLE DATA · NOT LIVE</span>
  const st = w.freshness?.current.state
  return st === 'fresh'
    ? <span className="flex items-center gap-1.5 rounded-md bg-lv-green/15 px-2 py-1 text-[11px] font-semibold tracking-wide text-lv-green"><span className="h-1.5 w-1.5 animate-pulse rounded-full bg-lv-green" />LIVE · {age(w.freshness?.current.age_minutes)}</span>
    : <span className="rounded-md bg-lv-orange/15 px-2 py-1 text-[11px] font-semibold tracking-wide text-lv-orange">STALE · last update {age(w.freshness?.current.age_minutes)}</span>
}

export default function HeatForecast() {
  const { isAdmin } = useAuth()
  const toast = useToast()
  const [source, setSource] = useState<'live' | 'sample'>('live')
  const [w, setW] = useState<KinfraWeather | null>(null)
  const [st, setSt] = useState<WeatherStatus | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const load = useCallback(() => {
    setW(null)
    Promise.all([api.kinfraWeather(source), api.weatherStatus()]).then(([a, b]) => { setW(a); setSt(b); setErr(null) }).catch((e: Error) => setErr(e.message))
  }, [source])
  useEffect(() => { load() }, [load])

  async function refreshNow() {
    setBusy(true)
    try {
      const r = await api.refreshWeather(true)
      const om = r.open_meteo
      toast(om.ok ? 'ok' : 'error', om.ok ? 'Live weather updated from Open-Meteo.' : `Open-Meteo: ${om.error}`)
      load()
    } catch (e) { toast('error', (e as Error).message) }
    setBusy(false)
  }

  return (
    <div className="space-y-4">
      <PageHeader title="HeatForecast" subtitle="Outdoor weather for the KINFRA Thumba study area. This is a separate data stream from the simulated demo-estate weather and never feeds it."
        actions={<div className="flex items-center gap-2">
          <div className="flex rounded-lg border border-line-2 p-0.5 text-sm">
            {(['live', 'sample'] as const).map((s) => (
              <button key={s} onClick={() => setSource(s)} className={`rounded-md px-3 py-1.5 ${source === s ? 'bg-brand text-white' : 'text-ink-2 hover:text-ink'}`}>{s === 'live' ? 'Live (Open-Meteo)' : 'Sample data'}</button>
            ))}
          </div>
          {isAdmin && <button className="btn" disabled={busy} onClick={() => void refreshNow()}><RefreshCw size={14} className={busy ? 'animate-spin' : ''} />Refresh now</button>}
        </div>} />
      {err && <ErrorBox message={err} />}
      {!w && !err && <Loading />}
      {w && !w.available && (
        <Panel title="Live weather is not available" icon={<WifiOff size={16} />}>
          <p className="text-sm">{w.error}</p>
          <p className="mt-2 text-sm text-ink-2">{w.hint}</p>
          {w.last_attempt && <p className="mt-2 text-xs text-ink-3">Last attempt: {wall(w.last_attempt)}</p>}
          <div className="mt-3 flex gap-2"><button className="btn" onClick={() => setSource('sample')}>View sample data (clearly labelled)</button></div>
          <div className="mt-3"><Note>HeatShed never fills a failed live request with sample or simulated values.</Note></div>
        </Panel>
      )}
      {w?.available && w.current && (
        <>
          <div className="grid grid-cols-1 gap-4 xl:grid-cols-[360px_minmax(0,1fr)]">
            <Panel title="Now at KINFRA Thumba" icon={<ThermometerSun size={16} />} actions={<SourceBadge w={w} />}>
              <div className="num text-5xl font-semibold tracking-tight">{c1(w.current.temperature_2m)}<span className="text-xl text-ink-2"> °C</span></div>
              <div className="mt-1 text-sm text-ink-2">Feels like {c1(w.current.apparent_temperature)} °C · humidity {w.current.relative_humidity_2m ?? '–'} %</div>
              <dl className="mt-4 grid grid-cols-2 gap-2 text-sm">
                <div className="rounded-lg bg-white/[0.03] px-3 py-2"><dt className="text-[11px] text-ink-3">Wind</dt><dd className="num">{c1(w.current.wind_speed_10m)} km/h</dd></div>
                <div className="rounded-lg bg-white/[0.03] px-3 py-2"><dt className="text-[11px] text-ink-3">Sunlight</dt><dd className="num">{w.current.shortwave_radiation ?? '–'} W/m²</dd></div>
              </dl>
              <dl className="mt-4 space-y-1 text-xs text-ink-2">
                <div><dt className="inline text-ink-3">Data: </dt><dd className="inline">{w.data_class}</dd></div>
                <div><dt className="inline text-ink-3">Valid for: </dt><dd className="inline num">{fmtDateTime(w.current.time)} IST</dd></div>
                <div><dt className="inline text-ink-3">Fetched: </dt><dd className="inline">{w.fetched_at ? wall(w.fetched_at) : 'bundled sample file'}</dd></div>
                {w.last_error && <div className="text-lv-orange">Latest refresh failed ({wall(w.last_error.at)}): {w.last_error.error}. Showing the last good data.</div>}
              </dl>
              <div className="mt-3"><Note>{w.provider_note}</Note></div>
            </Panel>
            <Panel title="Next 7 days, hourly" icon={<CloudSun size={16} />}>
              <ResponsiveContainer width="100%" height={260}>
                <ComposedChart data={w.hourly} margin={{ top: 8, right: 12, bottom: 0, left: -12 }}>
                  <defs><linearGradient id="gF" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#E53935" stopOpacity={0.3} /><stop offset="100%" stopColor="#E53935" stopOpacity={0} /></linearGradient></defs>
                  <CartesianGrid stroke="#262a31" vertical={false} />
                  <XAxis dataKey="time" tickFormatter={(t: string) => (t.endsWith('00:00') ? fmtDate(t).slice(0, 5) : t.slice(11, 16))} minTickGap={30} stroke="#70757E" fontSize={11} tickLine={false} />
                  <YAxis unit="°" domain={['dataMin - 1', 'dataMax + 1']} tickFormatter={(v: number) => v.toFixed(0)} stroke="#70757E" fontSize={11} tickLine={false} />
                  <Tooltip contentStyle={{ background: '#202329', border: '1px solid #3a3e46', borderRadius: 10, fontSize: 12 }} labelFormatter={(l) => `${fmtDateTime(String(l))} IST`} formatter={(v) => `${Number(v).toFixed(1)} °C`} />
                  <Legend wrapperStyle={{ fontSize: 12 }} iconType="plainline" />
                  <Area isAnimationActive={false} dataKey="temperature_2m" name="Air temperature" stroke="#FF5252" fill="url(#gF)" strokeWidth={2} dot={false} />
                  <Line isAnimationActive={false} dataKey="apparent_temperature" name="Feels like" stroke="#FF8A3D" strokeDasharray="4 3" dot={false} strokeWidth={1.3} />
                </ComposedChart>
              </ResponsiveContainer>
              <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-7">
                {w.daily?.map((d) => (
                  <div key={d.date} className="rounded-lg bg-white/[0.03] px-2.5 py-2" title={d.reason}>
                    <div className="text-[11px] text-ink-3">{fmtDayLabel(d.date)}</div>
                    <div className="num text-sm font-semibold">{c1(d.t_max)}° <span className="font-normal text-ink-2">/ {c1(d.t_min)}°</span></div>
                    <div className="mt-0.5 text-[11px] font-medium" style={{ color: CLASS[d.class]?.color }}>{CLASS[d.class]?.label ?? d.class}</div>
                  </div>
                ))}
              </div>
              <div className="mt-3"><Note>Heatwave check: IMD's coastal rule (max ≥ 37 °C and ≥ 4.5 °C above normal), using NASA POWER history for the normal{w.history ? ` (${w.history.label}, ${w.history.days} days)` : ''}. Without history it says so instead of guessing. This is not an official IMD warning.</Note></div>
            </Panel>
          </div>
        </>
      )}
      {st && (
        <Panel title="Data pipeline status" icon={<Satellite size={16} />}>
          <div className="grid gap-3 text-sm md:grid-cols-3">
            <div className="rounded-lg bg-white/[0.03] p-3"><div className="font-medium">Open-Meteo (current + forecast)</div>
              <div className="mt-1 text-xs text-ink-2">Mode: {st.mode} · refreshes every 30 min</div>
              <div className="text-xs text-ink-2">Last success: {wall(st.open_meteo.last_success)} {st.open_meteo.freshness.state !== 'never' && `(${st.open_meteo.freshness.state})`}</div></div>
            <div className="rounded-lg bg-white/[0.03] p-3"><div className="font-medium">NASA POWER (history, reanalysis)</div>
              <div className="mt-1 text-xs text-ink-2">Last success: {wall(st.nasa_power.last_success)}</div>
              <div className="text-xs text-ink-2">{st.nasa_power.window ? `Window ${st.nasa_power.window[0]} to ${st.nasa_power.window[1]}` : 'Not downloaded yet'}</div></div>
            <div className="rounded-lg bg-white/[0.03] p-3"><div className="font-medium">IMD</div><div className="mt-1 text-xs text-ink-2">{st.imd.reason}</div></div>
          </div>
          {st.recent_attempts.length > 0 && (
            <ul className="mt-3 space-y-1 text-xs text-ink-2">
              {st.recent_attempts.slice(0, 6).map((a, i) => (
                <li key={i}><span className={a.status === 'ok' ? 'text-lv-green' : 'text-lv-red'}>{a.status === 'ok' ? 'OK' : 'FAILED'}</span> · {a.provider} {a.kind} · {wall(a.fetched_at)}{a.error ? ` · ${a.error}` : ''}</li>
              ))}
            </ul>
          )}
        </Panel>
      )}
    </div>
  )
}
