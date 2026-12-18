/* eslint-disable @typescript-eslint/no-explicit-any */
import { useEffect, useMemo, useState } from 'react'
import { BrainCircuit, CheckCircle2, Database, Play, XCircle } from 'lucide-react'
import { api } from '../lib/api'
import type { MlDataset, MlModel } from '../lib/types'
import { Loading, Note, Panel } from './ui'
import { useToast } from './overlay'
import { fmtWall, fmtDate } from '../lib/format'

const ST: Record<string, string> = { promoted: '#3DBE7A', candidate: '#64B5F6', rejected: '#FF4D4D', retired: '#70757E' }
const NAMES: Record<string, string> = {
  indoor_surrogate: 'Indoor surrogate: emulates the HeatShed physics model (no measured data)',
  indoor_empirical_ornl: 'ORNL empirical, weather only: measured office building, USA (reference experiment)',
  indoor_empirical_ornl_hvac: 'ORNL empirical, weather + HVAC: measured office building, USA (reference experiment)',
  outdoor_nowcast: 'Outdoor nowcast: next-hour outdoor temperature',
}
const f3 = (v: any) => (typeof v === 'number' ? v.toFixed(3) : v ?? '—')

function Grid({ head, rows }: { head: string[]; rows: (string | number)[][] }) {
  return (
    <div className="overflow-x-auto"><table className="w-full text-[11.5px]">
      <thead><tr className="text-left text-ink-3">{head.map((h, i) => <th key={i} className={`py-1 pr-3 font-normal ${i ? 'text-right' : ''}`}>{h}</th>)}</tr></thead>
      <tbody>{rows.map((r, i) => <tr key={i} className="border-t border-line">{r.map((x, j) => <td key={j} className={`py-1 pr-3 ${j ? 'text-right tabular-nums' : ''}`}>{x}</td>)}</tr>)}</tbody>
    </table></div>
  )
}

function Card({ m }: { m: MlModel }) {
  const c: any = m.card, mt = c.metrics
  return (
    <div className="mt-3 grid gap-3 text-xs lg:grid-cols-2">
      <div className="space-y-3">
        <div className="rounded-lg bg-white/[0.03] p-3"><div className="mb-1 font-medium">Validation gates (fixed before training)</div>
          <ul className="space-y-1">{m.gates.checks.map((g) => <li key={g.name} className="flex items-start gap-1.5">{g.passed ? <CheckCircle2 size={13} className="mt-0.5 shrink-0 text-lv-green" /> : <XCircle size={13} className="mt-0.5 shrink-0 text-lv-red" />}<span>{g.name}{g.detail !== undefined && g.detail !== '' && <span className="text-ink-3"> · {String(g.detail)}</span>}</span></li>)}</ul></div>
        {mt.algorithm_comparison ? (
          <div className="rounded-lg bg-white/[0.03] p-3"><div className="mb-1 font-medium">Algorithms (chosen on validation MAE)</div>
            <Grid head={['Algorithm', 'Val MAE', 'Test MAE', 'Test RMSE', 'Bias', 'P95']} rows={Object.entries(mt.algorithm_comparison).map(([k, v]: any) =>
              [k + (k === m.algorithm ? ' ✓' : ''), f3(v.validation.mae), f3(v.test.mae), f3(v.test.rmse), f3(v.test.bias), f3(v.test.p95_abs_error)])} />
            {mt.baselines && <div className="mt-2"><Grid head={['Baseline', 'Test MAE', 'RMSE']} rows={Object.entries(mt.baselines).map(([k, v]: any) => [k.replace(/_/g, ' '), f3(v.mae), f3(v.rmse)])} /></div>}
          </div>
        ) : (
          <div className="rounded-lg bg-white/[0.03] p-3 space-y-1">
            <div><span className="text-ink-3">Algorithms on validation: </span>{Object.entries(mt.validation_by_algorithm).map(([k, v]) => `${k} ${Object.values(v as object)[0]}`).join(', ')}</div>
            <div><span className="text-ink-3">Baseline: </span>{Object.values(m.baseline).join(' · ')}</div>
            {mt.unseen_sheds && <div><span className="text-ink-3">Sheds never seen in training: </span>MAE {mt.unseen_sheds.mae_t_in} °C (air), {mt.unseen_sheds.mae_wbgt} °C (WBGT)</div>}
          </div>
        )}
        {Object.keys(mt.skipped_algorithms ?? {}).length > 0 && <div className="rounded-lg bg-lv-orange/10 p-2 text-lv-orange">Skipped: {Object.entries(mt.skipped_algorithms).map(([k, v]) => `${k} (${v})`).join('; ')}</div>}
        {mt.test_breakdown && (
          <div className="rounded-lg bg-white/[0.03] p-3"><div className="mb-1 font-medium">Chronological test period: error by HVAC scenario</div>
            <Grid head={['Scenario', 'MAE', 'Bias', 'n', 'Zone hold-out MAE', 'Unseen scenario MAE']} rows={Object.entries(mt.test_breakdown.by_scenario).map(([k, v]: any) =>
              [k.replace('_', ' '), f3(v.mae), f3(v.bias), v.n, f3(mt.zone_holdout?.by_scenario?.[k]?.mae), f3(mt.leave_one_scenario_out?.[k]?.mae)])} />
            <div className="mt-1 text-ink-3">Cooling {f3(mt.test_breakdown.by_season.cooling?.mae)} · heating {f3(mt.test_breakdown.by_season.heating?.mae)} · zone hold-out overall {f3(mt.zone_holdout?.mae)} °C. “Unseen scenario” = trained on the other six weeks (stress test, not a gate).</div>
          </div>
        )}
      </div>
      <div className="space-y-3">
        <div className="rounded-lg bg-white/[0.03] p-3 space-y-1">
          {c.task && <div><span className="text-ink-3">Task: </span>{c.task}</div>}
          <div><span className="text-ink-3">Use: </span>{m.intended_use}</div>
          {c.inputs_needed && <div><span className="text-ink-3">Inputs needed: </span>{c.inputs_needed}</div>}
          <div><span className="text-ink-3">Not for: </span>{m.not_for.join('; ')}</div>
          <div><span className="text-ink-3">Validated for real sites: </span>{m.validated_for.length ? m.validated_for.join(', ') : 'none'}</div>
          {c.statements && <ul className="mt-1 list-disc pl-4 text-lv-yellow">{c.statements.map((s: string) => <li key={s}>{s}</li>)}</ul>}
        </div>
        {c.provenance && (
          <div className="rounded-lg bg-white/[0.03] p-3 space-y-1"><div className="font-medium">Data provenance</div>
            <div><span className="text-ink-3">Targets: </span>{c.provenance.targets}</div>
            <div><span className="text-ink-3">Weather inputs: </span>{c.provenance.weather_inputs.map((w: any) => `${w.source}: ${w.type}`).join('; ')}</div>
            <div><span className="text-ink-3">Buildings: </span>{c.provenance.buildings}</div>
          </div>
        )}
        {c.validation && (
          <div className="rounded-lg bg-white/[0.03] p-3 space-y-1"><div className="font-medium">Validation method</div>
            <div>{c.validation.method}</div><div className="text-lv-yellow">{c.validation.caveat}</div>
            {c.feature_history && <div className="text-ink-3">{c.feature_history}</div>}
            <div className="text-ink-3">Resolution: {c.time_resolution} · train {c.data.train_rows.toLocaleString('en-IN')} rows, validation {c.data.val_rows.toLocaleString('en-IN')}, test {c.data.test_rows.toLocaleString('en-IN')}, zone hold-out {c.data.holdout_rows.toLocaleString('en-IN')}</div>
          </div>
        )}
        {c.dataset?.citation && <div className="rounded-lg bg-white/[0.03] p-3 text-ink-3">{c.dataset.citation} Data: {c.dataset.doi_data} · archive sha256 {String(c.dataset.archive_sha256 ?? '').slice(0, 16)}…</div>}
        <div className="text-ink-3">Created {fmtWall(m.created_at)} by {m.created_by}{m.promoted_at ? ` · promoted ${fmtWall(m.promoted_at)} by ${m.promoted_by}` : ''}</div>
      </div>
    </div>
  )
}

export function AdminML() {
  const toast = useToast()
  const [models, setModels] = useState<MlModel[] | null>(null)
  const [ds, setDs] = useState<MlDataset[] | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [open, setOpen] = useState<number | null>(null)
  const [outdoorDs, setOutdoorDs] = useState('nasa_power')
  const load = () => { api.mlModels().then(setModels).catch((e: Error) => toast('error', e.message)); api.mlDatasets().then(setDs).catch(() => setDs([])) }
  useEffect(load, []) // eslint-disable-line react-hooks/exhaustive-deps
  async function run(key: string, fn: () => Promise<unknown>, ok: string) {
    setBusy(key)
    try { await fn(); toast('ok', ok); load() } catch (e) { toast('error', (e as Error).message) }
    setBusy(null)
  }
  const byId = useMemo(() => Object.fromEntries((ds ?? []).map((d) => [d.id, d])), [ds])
  const ornlReady = !!byId.ornl?.processed && !byId.ornl.processed.is_sample
  const outdoor = byId[outdoorDs]
  const outdoorReady = !!outdoor?.processed && !outdoor.processed.is_sample
  const groups = useMemo(() => {
    const g: Record<string, MlModel[]> = {}
    for (const m of models ?? []) (g[m.name] ??= []).push(m)
    return g
  }, [models])
  const train = (key: string, body: Parameters<typeof api.mlTrain>[0], ok: string) => void run(key, () => api.mlTrain(body), ok)

  return (
    <div className="space-y-4">
      <Panel title="Train" icon={<Play size={16} />}>
        <div className="grid gap-3 text-sm md:grid-cols-3">
          <div className="rounded-lg border border-line p-3"><div className="font-medium">Indoor surrogate</div>
            <p className="mt-1 text-xs text-ink-2">Learns HeatShed's physics model on 48 random sheds. Targets are model output, not measurements.</p>
            <button className="btn btn-primary mt-2 h-8 text-xs" disabled={busy !== null} onClick={() => train('s', { kind: 'indoor_surrogate', sheds: 48 }, 'Surrogate trained. Check its gates before promoting.')}>
              {busy === 's' ? 'Training (about a minute)…' : 'Train surrogate'}</button></div>
          <div className="rounded-lg border border-line p-3"><div className="font-medium">ORNL empirical (measured office data)</div>
            <p className="mt-1 text-xs text-ink-2">{ornlReady ? `Ingested: ${byId.ornl.processed!.rows.toLocaleString('en-IN')} one-minute zone rows.` : 'Ingest ORNL below first.'} Takes about 1–2 minutes per model.</p>
            <div className="mt-2 flex flex-wrap gap-2">
              <button className="btn h-8 text-xs" disabled={busy !== null || !ornlReady} onClick={() => train('ow', { kind: 'indoor_empirical', dataset: 'ornl', config: 'weather' }, 'ORNL weather-only model trained.')}>{busy === 'ow' ? 'Training…' : 'Weather only'}</button>
              <button className="btn h-8 text-xs" disabled={busy !== null || !ornlReady} onClick={() => train('oh', { kind: 'indoor_empirical', dataset: 'ornl', config: 'weather_hvac' }, 'ORNL weather + HVAC model trained.')}>{busy === 'oh' ? 'Training…' : 'Weather + HVAC'}</button>
            </div></div>
          <div className="rounded-lg border border-line p-3"><div className="font-medium">Outdoor nowcast</div>
            <p className="mt-1 text-xs text-ink-2">Next-hour outdoor temperature from real NASA POWER or ERA5-Land data. {outdoorReady ? '' : 'Needs a real (not sample) ingested dataset.'}</p>
            <div className="mt-2 flex flex-wrap gap-2">
              <select className="field h-8 text-xs" value={outdoorDs} onChange={(e) => setOutdoorDs(e.target.value)} aria-label="Outdoor dataset"><option value="nasa_power">NASA POWER</option><option value="era5_land">ERA5-Land</option></select>
              <button className="btn h-8 text-xs" disabled={busy !== null || !outdoorReady} onClick={() => train('od', { kind: 'outdoor_nowcast', dataset: outdoorDs }, 'Outdoor nowcast trained.')}>{busy === 'od' ? 'Training…' : 'Train'}</button>
            </div></div>
        </div>
      </Panel>
      <Panel title="Model registry" icon={<BrainCircuit size={16} />} bodyClass="p-0">
        {!models ? <Loading /> : models.length === 0 ? <p className="px-4 py-6 text-sm text-ink-2">No models yet. Train one above.</p> : (
          <div className="divide-y divide-line">{Object.entries(groups).map(([name, ms]) => (
            <div key={name} className="px-4 py-3">
              <div className="text-sm font-medium">{NAMES[name] ?? name}</div>
              <div className="mt-2 overflow-x-auto"><table className="w-full text-xs">
                <thead><tr className="text-left text-ink-3"><th className="py-1 pr-3 font-normal">Version</th><th className="pr-3 font-normal">Algorithm</th><th className="pr-3 text-right font-normal">Test MAE</th>
                  <th className="pr-3 text-right font-normal">Baseline</th><th className="pr-3 text-right font-normal">Hold-out</th><th className="pr-3 font-normal">Gates</th><th className="pr-3 font-normal">Status</th><th /></tr></thead>
                <tbody>{ms.map((m) => {
                  const mt: any = m.card.metrics
                  const hold = mt.zone_holdout?.mae ?? mt.unseen_sheds?.mae_t_in
                  const base = mt.baseline?.test_mae ?? mt.baseline?.test_mae_t_in
                  return [
                    <tr key={m.id} className="cursor-pointer border-t border-line hover:bg-white/[0.02]" onClick={() => setOpen(open === m.id ? null : m.id)}>
                      <td className="py-1.5 pr-3">v{m.version}{(m.card as any).feature_iteration ? <span className="text-ink-3"> · features it. {(m.card as any).feature_iteration}</span> : null}</td>
                      <td className="pr-3">{m.algorithm}</td><td className="pr-3 text-right tabular-nums">{f3(m.test_mae)}</td><td className="pr-3 text-right tabular-nums">{f3(base)}</td>
                      <td className="pr-3 text-right tabular-nums">{f3(hold)}</td>
                      <td className="pr-3">{m.gates.passed ? <span className="text-lv-green">all passed</span> : <span className="text-lv-red">{m.gates.checks.filter((g) => !g.passed).length} failed</span>}</td>
                      <td className="pr-3"><span className="rounded-md px-2 py-0.5 font-medium capitalize" style={{ color: ST[m.status], background: `${ST[m.status]}1a` }}>{m.status}</span></td>
                      <td className="py-1 text-right" onClick={(e) => e.stopPropagation()}>
                        {m.status === 'candidate' && <button className="btn h-7 text-xs" disabled={busy !== null} onClick={() => void run(`p${m.id}`, () => api.mlModelOp(m.id, 'promote'), `${m.name} v${m.version} promoted`)}>Promote</button>}
                        {m.status === 'promoted' && <button className="btn h-7 text-xs" disabled={busy !== null} onClick={() => void run(`r${m.id}`, () => api.mlModelOp(m.id, 'retire'), 'Retired')}>Retire</button>}
                      </td>
                    </tr>,
                    open === m.id && <tr key={`d${m.id}`}><td colSpan={8} className="pb-3"><Card m={m} /></td></tr>,
                  ]
                })}</tbody>
              </table></div>
            </div>))}</div>
        )}
        <div className="px-4 py-3"><Note>Splits are chronological. Only models whose every gate passed can be promoted; failed models stay visible as “rejected”. The surrogate imitates HeatShed's physics model. The ORNL models were trained on measured data from one office building in Tennessee, USA: they are a reference experiment and are not validated for KINFRA or any Kerala factory. No model here is certified for occupational heat-stress assessment.</Note></div>
      </Panel>
      <Panel title="Training datasets" icon={<Database size={16} />} bodyClass="p-0">
        {!ds ? <Loading /> : (
          <ul className="divide-y divide-line">{ds.map((d) => (
            <li key={d.id} className="flex flex-wrap items-start justify-between gap-3 px-4 py-3 text-sm">
              <div className="min-w-0 flex-1"><div className="font-medium">{d.title} <span className="text-xs font-normal text-ink-3">({d.id})</span></div>
                <div className="text-xs text-ink-2">{d.how}</div>
                <div className="mt-0.5 break-all text-[11px] text-ink-3">Folder: {d.raw_folder} · raw files: {d.raw_files.length ? d.raw_files.slice(0, 6).join(', ') + (d.raw_files.length > 6 ? ` +${d.raw_files.length - 6}` : '') : 'none'} · {d.licence}</div>
                {d.processed && <div className={`mt-0.5 text-[11px] ${d.processed.is_sample ? 'text-lv-yellow' : 'text-lv-green'}`}>Ingested: {d.processed.rows.toLocaleString('en-IN')} rows · {d.processed.data_class}{d.processed.time_range ? ` · ${fmtDate(d.processed.time_range[0])} to ${fmtDate(d.processed.time_range[1])}` : ''}</div>}
              </div>
              <button className="btn h-8 text-xs" disabled={busy !== null || (d.kind !== 'satellite' && !d.raw_files.length)} onClick={() => void run(`i${d.id}`, () => api.mlIngest(d.id), `${d.title} ingested`)}>{busy === `i${d.id}` ? 'Ingesting…' : 'Ingest'}</button>
            </li>))}</ul>
        )}
        <div className="px-4 py-3"><Note>Most datasets need a free account or a manual download, so HeatShed never fetches them silently. Put the files in the folder shown and press Ingest, or use the command line (docs/ml/README.md). Raw files are never modified.</Note></div>
      </Panel>
    </div>
  )
}
