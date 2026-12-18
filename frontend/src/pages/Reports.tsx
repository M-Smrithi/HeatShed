import { useState } from 'react'
import { Download, FileSpreadsheet, FileText } from 'lucide-react'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { useSim } from '../lib/sim'
import { Note, PageHeader, Panel } from '../components/ui'
import { useToast } from '../components/overlay'

const CSVS = [
  { kind: 'buildings', label: 'Buildings', what: 'Properties, installed measures and data source of each building.' },
  { kind: 'alerts', label: 'Alerts', what: 'Every alert with severity, workflow, who acknowledged, assigned and resolved it, and why.' },
  { kind: 'actions', label: 'Work orders', what: 'HeatAction work orders with status, owner, due date, cost and verification result.' },
  { kind: 'plans', label: 'Saved plans', what: 'HeatFix plans with cost, NPV range and payback.' },
]

export default function Reports() {
  const { buildings, selectedId } = useSim()
  const { isAdmin } = useAuth()
  const toast = useToast()
  const [bid, setBid] = useState(selectedId)
  const [days, setDays] = useState(7)
  const [busy, setBusy] = useState<string | null>(null)
  async function get(path: string, key: string) {
    setBusy(key)
    try { const n = await api.download(path); toast('ok', `Downloaded ${n}`) } catch (e) { toast('error', (e as Error).message) }
    setBusy(null)
  }
  const btn = (path: string, key: string, label = 'Download') => (
    <button className="btn" disabled={busy !== null} onClick={() => void get(path, key)}><Download size={14} />{busy === key ? 'Preparing…' : label}</button>
  )
  return (
    <div className="space-y-4">
      <PageHeader title="Reports" subtitle={`PDF reports and CSV exports of ${isAdmin ? 'the whole estate' : 'your buildings'}. Every file says that the estate is fictional and the values are simulated estimates.`} />
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Panel title="Estate heat report (PDF)" icon={<FileText size={16} />}>
          <p className="text-sm text-ink-2">Heat level of every building, active alerts, open work orders, saved plans with costs, and a page on data sources and limitations. Generated at the current plant-clock time.</p>
          <div className="mt-3">{btn('/reports/estate.pdf', 'estate')}</div>
        </Panel>
        <Panel title="Building report (PDF)" icon={<FileText size={16} />}>
          <p className="text-sm text-ink-2">One building: properties, the last 72 hours as a chart, likely causes, alerts, plans and work orders.</p>
          <div className="mt-3 flex flex-wrap gap-2">
            <select id="rep-building" className="field" value={bid} onChange={(e) => setBid(e.target.value)} aria-label="Building">
              {buildings.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</select>
            {btn(`/reports/building/${bid}.pdf`, 'building')}
          </div>
        </Panel>
      </div>
      <Panel title="CSV exports" icon={<FileSpreadsheet size={16} />} bodyClass="p-0">
        <ul className="divide-y divide-line">
          {CSVS.map((c) => (
            <li key={c.kind} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
              <div className="min-w-0"><div className="font-medium">{c.label}</div><div className="text-xs text-ink-2">{c.what}</div></div>
              {btn(`/reports/${c.kind}.csv`, c.kind)}
            </li>
          ))}
          <li className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
            <div className="min-w-0"><div className="font-medium">Hourly readings</div><div className="text-xs text-ink-2">Simulated hourly values for one building up to the plant clock, with the provenance of every row.</div></div>
            <div className="flex flex-wrap gap-2">
              <select className="field" value={bid} onChange={(e) => setBid(e.target.value)} aria-label="Building for readings">{buildings.map((b) => <option key={b.id} value={b.id}>{b.id}</option>)}</select>
              <select className="field" value={days} onChange={(e) => setDays(Number(e.target.value))} aria-label="Days"><option value={2}>2 days</option><option value={7}>7 days</option><option value={30}>30 days</option></select>
              {btn(`/reports/readings.csv?building_id=${bid}&days=${days}`, 'readings')}
            </div>
          </li>
          {isAdmin && (
            <li className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
              <div className="min-w-0"><div className="font-medium">Activity log (Admin)</div><div className="text-xs text-ink-2">Every recorded action: logins, edits, alert decisions, reports, scenario runs.</div></div>
              {btn('/reports/audit.csv', 'audit')}
            </li>
          )}
        </ul>
      </Panel>
      <Note>Money in PDFs is written "Rs" because the built-in PDF font has no rupee sign. CSV files open in Excel with the correct characters. Each download is recorded in the activity log.</Note>
    </div>
  )
}
