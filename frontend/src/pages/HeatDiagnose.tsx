import { useEffect, useState } from 'react'
import { CheckCircle2, CircleDashed, Search, Stethoscope } from 'lucide-react'
import { api } from '../lib/api'
import { useSim } from '../lib/sim'
import type { Diagnosis } from '../lib/types'
import { BuildingPicker } from '../components/BuildingPicker'
import { DataChip, ErrorBox, Loading, Note, PageHeader, Panel } from '../components/ui'
import { Link } from 'react-router-dom'
import { fixLink } from '../lib/fixparams'
import type { FixOption } from '../lib/types'

/** Which HeatFix measures address each diagnosed cause (first applicable one is suggested). */
const FIX_FOR: Record<string, string[]> = {
  roof_solar_gain: ['cool_roof', 'radiant_barrier', 'underdeck_insulation', 'solar_canopy'],
  poor_ventilation: ['exhaust_fans', 'turbo_vents'],
  machinery_heat: ['machine_hoods', 'exhaust_fans'],
  hot_weather: ['cool_roof', 'solar_canopy', 'exhaust_fans'],
  high_humidity: ['exhaust_fans'],
}

const STATUS_STYLE = { likely: '#FF5252', possible: '#F2C94C', unlikely: '#70757E' }

export default function HeatDiagnose() {
  const { selectedId, version } = useSim()
  const [d, setD] = useState<Diagnosis | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [win, setWin] = useState(72)
  const [opts, setOpts] = useState<FixOption[]>([])
  useEffect(() => { api.fixOptions(selectedId).then((r) => setOpts(r.options)).catch(() => setOpts([])) }, [selectedId])
  const usable = (id: string) => opts.some((o) => o.id === id && o.applicable && o.modelled)
  useEffect(() => {
    api.diagnosis(selectedId, win).then((x) => { setD(x); setErr(null) }).catch((e: Error) => setErr(e.message))
  }, [selectedId, win, version])

  return (
    <div>
      <PageHeader title="HeatDiagnose" subtitle="Why is this building hot? Each possible cause is scored by simple, visible checks on the readings and the building record."
        actions={<div className="flex flex-wrap gap-2"><BuildingPicker />
          <select className="field" value={win} onChange={(e) => setWin(Number(e.target.value))} aria-label="Window">
            <option value={48}>Last 2 days</option><option value={72}>Last 3 days</option><option value={168}>Last 7 days</option>
          </select></div>} />
      {err && <ErrorBox message={err} />}
      {!d ? <Loading /> : (
        <div className="space-y-4">
          <Panel>
            <div className="flex flex-wrap items-start justify-between gap-3">
              <p className="max-w-3xl text-[1.05rem] leading-relaxed">{d.summary}</p>
              <div className="flex gap-1.5"><DataChip kind="simulated" /><DataChip kind="estimate" /></div>
            </div>
          </Panel>
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2 2xl:grid-cols-3">
            {d.causes.map((c) => (
              <Panel key={c.cause} title={c.label} icon={<Stethoscope size={16} />}
                actions={<span className="rounded-full px-2.5 py-1 text-xs font-medium capitalize" style={{ color: STATUS_STYLE[c.status], background: `${STATUS_STYLE[c.status]}1a` }}>{c.status}</span>}>
                <div className="flex items-center gap-3">
                  <div className="h-2 flex-1 overflow-hidden rounded-full bg-white/5">
                    <div className="h-full rounded-full" style={{ width: `${c.score * 100}%`, background: STATUS_STYLE[c.status] }} />
                  </div>
                  <span className="num text-sm text-ink-2">{Math.round(c.score * 100)}%</span>
                </div>
                <ul className="mt-3 space-y-2">
                  {c.evidence.map((e) => (
                    <li key={e.check} className="flex gap-2 text-sm">
                      {e.passed ? <CheckCircle2 size={16} className="mt-0.5 shrink-0 text-hi" /> : <CircleDashed size={16} className="mt-0.5 shrink-0 text-ink-3" />}
                      <div className="min-w-0">
                        <div className={e.passed ? '' : 'text-ink-2'}>{e.check}</div>
                        <div className="num text-xs text-ink-3">
                          {e.value != null && <>{e.value} {e.unit === 'attribute' ? '' : e.unit} · </>}rule {e.rule} · {e.source} · weight {e.weight}
                        </div>
                      </div>
                    </li>
                  ))}
                </ul>
                <div className="mt-3 flex gap-2 rounded-lg bg-white/[0.03] p-2.5 text-xs text-ink-2"><Search size={14} className="mt-0.5 shrink-0" />{c.recommended_inspection}</div>
                {c.status !== 'unlikely' && (FIX_FOR[c.cause] ?? []).some(usable) && (() => {
                  const ids = (FIX_FOR[c.cause] ?? []).filter(usable).slice(0, 2)
                  return <div className="mt-2 flex flex-wrap gap-2">{ids.map((id) => (
                    <Link key={id} className="btn h-8 text-xs" to={fixLink('heatfix', selectedId, [id])}>Test {opts.find((o) => o.id === id)?.label.toLowerCase()} in HeatFix →</Link>))}</div>
                })()}
                {c.cause === 'high_humidity' && c.status !== 'unlikely' && <p className="mt-2 text-[11px] text-ink-3">Evaporative coolers add humidity, so they help heat stress little here.</p>}
              </Panel>
            ))}
            <Panel title="What we don't know yet">
              <ul className="list-disc space-y-1 pl-5 text-sm text-ink-2">{d.missing_information.map((m) => <li key={m}>{m}</li>)}</ul>
              <div className="mt-3"><Note>These are likely causes from simulated data, not confirmed site findings. Rules: backend/app/services/heatdiagnose.py.</Note></div>
            </Panel>
          </div>
        </div>
      )}
    </div>
  )
}
