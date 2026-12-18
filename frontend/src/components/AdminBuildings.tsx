import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { Archive, ArchiveRestore, Undo2, Building2, MapPin, Pencil, Plus, Search, X } from 'lucide-react'
import { api } from '../lib/api'
import { useSim } from '../lib/sim'
import type { AdminBuildingFull, BuildingOptions } from '../lib/types'
import { fmtWall, LEVELS } from '../lib/format'
import { EstateMap, type Ghost } from './EstateMap'
import { Modal, useToast } from './overlay'
import { DataChip, LevelBadge, Loading, Panel } from './ui'

const wall = fmtWall

/** Admin building management for the fictional demo estate. Every rule is enforced by the backend too. */
export function AdminBuildings({ onChanged }: { onChanged: () => Promise<void> }) {
  const toast = useToast()
  const { refresh, version } = useSim()
  const [list, setList] = useState<AdminBuildingFull[] | null>(null)
  const [opts, setOpts] = useState<BuildingOptions | null>(null)
  const [q, setQ] = useState('')
  const [type, setType] = useState('')
  const [risk, setRisk] = useState('')
  const [status, setStatus] = useState<'active' | 'archived' | 'all'>('active')
  const [sel, setSel] = useState<string | null>(null)
  const [editing, setEditing] = useState<AdminBuildingFull | 'new' | null>(null)
  const [archiving, setArchiving] = useState<AdminBuildingFull | null>(null)

  const load = async () => {
    try { setList(await api.admin.buildings({ q: q || undefined, use_type: type || undefined, risk: risk || undefined, status })) }
    catch (e) { toast('error', (e as Error).message) }
  }
  useEffect(() => { const t = setTimeout(() => void load(), 200); return () => clearTimeout(t) }, [q, type, risk, status, version]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { api.admin.buildingOptions().then(setOpts).catch((e: Error) => toast('error', e.message)) }, [toast])
  const detail = list?.find((b) => b.id === sel) ?? null

  async function after(msg: string, id?: string) {
    toast('ok', msg); await load(); await refresh(); await onChanged()
    if (id) setSel(id)
  }
  async function restore(b: AdminBuildingFull) {
    try { await api.admin.restoreBuilding(b.id); await after(`${b.id} restored. Monitoring resumes from the plant clock.`, b.id) }
    catch (e) { toast('error', (e as Error).message) }
  }

  async function clearFixes(b: AdminBuildingFull) {
    if (!window.confirm(`Remove the ${b.retrofits?.length} installed measure(s) from ${b.id} in the digital twin and re-simulate it? Work orders keep their history.`)) return
    try { await api.admin.clearRetrofits(b.id); await after(`${b.id}: installed measures removed and readings re-simulated.`, b.id) }
    catch (e) { toast('error', (e as Error).message) }
  }

  return (
    <div className="grid grid-cols-1 gap-4 2xl:grid-cols-[minmax(0,1fr)_400px]">
      <Panel title={`Buildings (${list?.length ?? '…'})`} icon={<Building2 size={16} />} bodyClass="p-0"
        actions={<button className="btn btn-primary" onClick={() => setEditing('new')}><Plus size={15} />Add building</button>}>
        <div className="flex flex-wrap gap-2 border-b border-line px-4 py-3">
          <label className="relative"><Search size={14} className="absolute top-1/2 left-2.5 -translate-y-1/2 text-ink-3" />
            <input id="bld-search" className="field w-52 pl-8" placeholder="Search ID, name or type" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search buildings" /></label>
          <select className="field" value={type} onChange={(e) => setType(e.target.value)} aria-label="Building type">
            <option value="">All types</option>{opts?.building_types.map((t) => <option key={t}>{t}</option>)}</select>
          <select className="field" value={risk} onChange={(e) => setRisk(e.target.value)} aria-label="Risk level">
            <option value="">Any risk</option>{LEVELS.map((l) => <option key={l.name} value={l.name}>{l.label}</option>)}</select>
          <select className="field" value={status} onChange={(e) => setStatus(e.target.value as typeof status)} aria-label="Status">
            <option value="active">Active</option><option value="archived">Archived</option><option value="all">All</option></select>
          {(q || type || risk || status !== 'active') && <button className="btn" onClick={() => { setQ(''); setType(''); setRisk(''); setStatus('active') }}><X size={14} />Clear</button>}
        </div>
        {!list ? <Loading /> : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[900px] text-sm">
              <thead><tr className="border-b border-line text-left text-xs text-ink-3">
                {['Building', 'Type', 'Roof', 'Area', 'Ventilation', 'Facility Manager', 'Risk now', 'Status', ''].map((h) => <th key={h} className="px-4 py-2.5 font-normal">{h}</th>)}
              </tr></thead>
              <tbody>
                {list.map((b) => (
                  <tr key={b.id} onClick={() => setSel(b.id)} className={`cursor-pointer border-b border-line last:border-0 hover:bg-white/[0.03] ${sel === b.id ? 'bg-brand/[0.07]' : ''} ${b.is_active ? '' : 'opacity-60'}`}>
                    <td className="px-4 py-2.5"><div className="font-medium">{b.id}</div><div className="max-w-[180px] truncate text-xs text-ink-2">{b.name}</div></td>
                    <td className="px-4 py-2.5 text-ink-2">{b.use_type}</td>
                    <td className="max-w-[170px] truncate px-4 py-2.5 text-ink-2" title={b.roof_label}>{b.roof_label}</td>
                    <td className="num px-4 py-2.5 whitespace-nowrap">{b.floor_area_m2.toLocaleString('en-IN')} m²</td>
                    <td className="num px-4 py-2.5 whitespace-nowrap">{b.ach} ACH</td>
                    <td className="px-4 py-2.5 text-ink-2">{b.managers.map((m) => m.name).join(', ') || <span className="text-ink-3">None</span>}</td>
                    <td className="px-4 py-2.5">{b.current_level != null ? <LevelBadge level={b.current_level} size="sm" /> : <span className="text-xs text-ink-3">–</span>}</td>
                    <td className="px-4 py-2.5"><span className={`rounded-md px-2 py-0.5 text-xs ${b.is_active ? 'bg-lv-green/15 text-lv-green' : 'bg-white/5 text-ink-3'}`}>{b.is_active ? 'Active' : 'Archived'}</span></td>
                    <td className="px-4 py-2.5" onClick={(e) => e.stopPropagation()}><div className="flex justify-end gap-1.5">
                      {b.is_active ? <>
                        <button className="btn h-8 text-xs" onClick={() => setEditing(b)}><Pencil size={13} />Edit</button>
                        {!!b.retrofits?.length && <button className="btn h-8 text-xs" title="Demo reset: remove measures installed through HeatAction" onClick={() => void clearFixes(b)}><Undo2 size={13} />Fixes ({b.retrofits.length})</button>}
                        <button className="btn h-8 text-xs" onClick={() => setArchiving(b)}><Archive size={13} />Archive</button>
                      </> : <button className="btn h-8 text-xs" onClick={() => void restore(b)}><ArchiveRestore size={13} />Restore</button>}
                    </div></td>
                  </tr>
                ))}
                {list.length === 0 && <tr><td colSpan={9} className="px-4 py-8 text-center text-ink-3">No buildings match these filters.</td></tr>}
              </tbody>
            </table>
          </div>
        )}
        <p className="border-t border-line px-4 py-2.5 text-xs text-ink-3">Fictional demo estate. Edits to size, roof, ventilation, machines or workers re-run the thermal model from the current plant-clock time; earlier readings stay as they were. Archiving keeps all readings, alerts and audit records.</p>
      </Panel>

      <Panel title={detail ? `${detail.id} details` : 'Building details'} icon={<MapPin size={16} />}>
        {!detail ? <p className="text-sm text-ink-3">Select a building to see its details and location.</p> : <Details b={detail} plan={opts?.plan} onEdit={() => setEditing(detail)} />}
      </Panel>

      {editing && opts && <BuildingForm b={editing === 'new' ? null : editing} opts={opts} onClose={() => setEditing(null)}
        onSaved={(b, created) => { setEditing(null); void after(created ? `${b.id} added and simulated.` : b.recalculated_from ? `${b.id} saved. Estimates recalculated from ${b.recalculated_from.replace('T', ' ')}.` : `${b.id} saved.`, b.id) }} />}
      {archiving && <ArchiveDialog b={archiving} onClose={() => setArchiving(null)} onDone={() => { const id = archiving.id; setArchiving(null); setStatus('all'); void after(`${id} archived. Its history is kept.`, id) }} />}
    </div>
  )
}

function Details({ b, plan, onEdit }: { b: AdminBuildingFull; plan?: BuildingOptions['plan']; onEdit: () => void }) {
  const { buildings } = useSim()
  const ghost: Ghost = { x: b.x, y: b.y, w: b.width_m, d: b.depth_m, ok: b.is_active }
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2"><span className="font-medium">{b.name}</span><DataChip kind="synthetic" />{b.current_level != null && <LevelBadge level={b.current_level} size="sm" />}</div>
      <EstateMap buildings={buildings} selectedId={b.id} mode="level" height={220} plan={plan} ghost={b.is_active ? null : ghost} />
      <dl className="grid grid-cols-2 gap-x-3 gap-y-2 text-sm">
        {[['Type', b.use_type], ['Plan position', `x ${b.x} m, y ${b.y} m`], ['Size', `${b.width_m} × ${b.depth_m} m, ${b.height_m} m high`],
          ['Floor area', `${b.floor_area_m2.toLocaleString('en-IN')} m²`], ['Roof', b.roof_label],
          ['Roof properties', `absorptance ${b.roof_properties.absorptance}, emissivity ${b.roof_properties.emissivity}`],
          ['Insulation', b.has_insulation ? 'Insulated roof' : 'None (from roof type)'], ['Ventilation', `${b.ach} air changes/h`],
          ['Machine heat', `${b.machine_w_m2} W/m²`], ['Workers', `${b.workers} · ${b.workload_class} work`],
          ['Facility Manager', b.managers.map((m) => m.name).join(', ') || 'None'], ['History', `${b.reading_count} readings · ${b.alert_count} alerts`]].map(([k, v]) => (
          <div key={k} className="min-w-0"><dt className="text-xs text-ink-3">{k}</dt><dd className="truncate" title={v}>{v}</dd></div>
        ))}
      </dl>
      {!b.is_active && <p className="rounded-lg bg-white/[0.04] px-3 py-2 text-xs text-ink-2">Archived {wall(b.archived_at)} by {b.archived_by}. Restore it to edit or monitor again.</p>}
      <div className="flex flex-wrap gap-2">
        {b.is_active && <button className="btn" onClick={onEdit}><Pencil size={14} />Edit</button>}
        <Link className="btn" to={`/heatalert?building=${b.id}`}>Alerts</Link>
        {b.is_active && <Link className="btn" to="/heatsense">Readings</Link>}
      </div>
      <p className="text-[11px] text-ink-3">{b.provenance}</p>
    </div>
  )
}

type Form = Record<string, string>
const NUM = ['x', 'y', 'width_m', 'depth_m', 'height_m', 'ach', 'machine_w_m2', 'workers']

function BuildingForm({ b, opts, onClose, onSaved }: { b: AdminBuildingFull | null; opts: BuildingOptions; onClose: () => void; onSaved: (b: AdminBuildingFull, created: boolean) => void }) {
  const toast = useToast()
  const { buildings } = useSim()
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [f, setF] = useState<Form>(b ? {
    name: b.name, use_type: b.use_type, x: String(b.x), y: String(b.y), width_m: String(b.width_m), depth_m: String(b.depth_m),
    height_m: String(b.height_m), roof_type: b.roof_type, ach: String(b.ach), machine_w_m2: String(b.machine_w_m2), workers: String(b.workers), workload_class: b.workload_class,
  } : { id: '', name: '', use_type: '', x: '250', y: '20', width_m: '30', depth_m: '20', height_m: '7', roof_type: 'metal_bare', ach: '6', machine_w_m2: '10', workers: '20', workload_class: 'moderate' })
  const [mgrs, setMgrs] = useState<number[]>(b ? b.managers.map((m) => m.id) : [])
  const set = (k: string, v: string) => setF((x) => ({ ...x, [k]: v }))
  const roof = opts.roof_types.find((r) => r.id === f.roof_type)
  const idOk = !f.id || new RegExp(opts.id_pattern).test(f.id.toUpperCase())

  const ghost = useMemo<Ghost | null>(() => {
    const [x, y, w, d] = ['x', 'y', 'width_m', 'depth_m'].map((k) => Number(f[k]))
    if ([x, y, w, d].some((v) => !Number.isFinite(v))) return null
    const inside = x >= 0 && y >= 0 && x + w <= opts.plan.width_m && y + d <= opts.plan.depth_m
    const clash = buildings.some((o) => {
      if (o.id === b?.id) return false
      const ring = o.footprint.coordinates[0]
      const ox = Math.min(...ring.map((p) => p[0])), oy = Math.min(...ring.map((p) => p[1]))
      return x < ox + o.width_m + 2 && ox < x + w + 2 && y < oy + o.depth_m + 2 && oy < y + d + 2
    })
    return { x, y, w, d, ok: inside && !clash }
  }, [f, buildings, opts.plan, b])

  async function submit(e: FormEvent) {
    e.preventDefault()
    setErr(null)
    const v: Record<string, unknown> = {}
    for (const [k, val] of Object.entries(f)) if (val !== '') v[k] = NUM.includes(k) ? Number(val) : k === 'id' ? val.toUpperCase() : val
    v.manager_ids = mgrs
    if (b) {
      const cur: Record<string, unknown> = { ...b, manager_ids: b.managers.map((m) => m.id) }
      for (const k of Object.keys(v)) if (JSON.stringify(cur[k]) === JSON.stringify(v[k])) delete v[k]
      if (Object.keys(v).length === 0) { onClose(); return }
    }
    setBusy(true)
    try {
      const r = b ? await api.admin.updateBuilding(b.id, v) : await api.admin.createBuilding(v)
      onSaved(r, !b)
    } catch (er) { setErr((er as Error).message); toast('error', (er as Error).message) }
    setBusy(false)
  }

  const field = (k: string, label: string, type = 'number', step = '0.5', extra: Record<string, unknown> = {}) => (
    <label key={k} className="block text-sm"><span className="mb-1 block text-ink-2">{label}</span>
      <input id={`bf-${k}`} className="field w-full" type={type} step={step} value={f[k] ?? ''} onChange={(e) => set(k, e.target.value)} {...extra} /></label>
  )
  return (
    <Modal title={b ? `Edit ${b.id}` : 'Add a building to the demo estate'} onClose={onClose} width="max-w-4xl">
      <form className="grid grid-cols-1 gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]" onSubmit={submit}>
        <div className="grid grid-cols-2 content-start gap-3">
          {!b && <div className="col-span-2">{field('id', 'Building ID (optional, e.g. WH-101; blank = next B-xx)', 'text', undefined, { maxLength: 9, placeholder: 'Auto', 'aria-invalid': !idOk })}
            {!idOk && <span className="mt-1 block text-xs text-lv-red">Use 1–4 capital letters, a dash and 2–4 digits.</span>}</div>}
          <div className="col-span-2">{field('name', 'Name', 'text', undefined, { maxLength: 80, placeholder: 'Shed …' })}</div>
          <label className="col-span-2 block text-sm"><span className="mb-1 block text-ink-2">Building type</span>
            <select id="bf-use_type" className="field w-full" required value={f.use_type} onChange={(e) => set('use_type', e.target.value)}>
              <option value="">Choose a type</option>{[...new Set([...opts.building_types, f.use_type].filter(Boolean))].map((t) => <option key={t}>{t}</option>)}</select></label>
          {field('width_m', 'Width (m, 10–80)', 'number', '1', { min: 10, max: 80, required: true })}
          {field('depth_m', 'Depth (m, 10–60)', 'number', '1', { min: 10, max: 60, required: true })}
          {field('height_m', 'Height (m, 3–20)', 'number', '0.5', { min: 3, max: 20, required: true })}
          <div className="text-sm"><span className="mb-1 block text-ink-2">Floor area</span><div className="num field flex w-full items-center text-ink-2">{(Number(f.width_m) * Number(f.depth_m) || 0).toLocaleString()} m²</div></div>
          <label className="col-span-2 block text-sm"><span className="mb-1 block text-ink-2">Roof material</span>
            <select id="bf-roof_type" className="field w-full" value={f.roof_type} onChange={(e) => set('roof_type', e.target.value)}>{opts.roof_types.map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}</select>
            {roof && <span className="mt-1 block text-xs text-ink-3">Solar absorptance {roof.absorptance} · emissivity {roof.emissivity} · roof-to-room conductance {roof.u_in} W/m²K · {roof.id === 'metal_insulated' ? 'insulated' : 'no insulation'}</span>}</label>
          {field('ach', 'Ventilation (air changes/h)', 'number', '0.5', { min: 0.5, max: 30, required: true })}
          {field('machine_w_m2', 'Machine heat (W/m²)', 'number', '1', { min: 0, max: 150, required: true })}
          {field('workers', 'Workers', 'number', '1', { min: 0, max: 500, required: true })}
          <label className="block text-sm"><span className="mb-1 block text-ink-2">Workload</span>
            <select id="bf-workload_class" className="field w-full" value={f.workload_class} onChange={(e) => set('workload_class', e.target.value)}>
              <option value="light">Light</option><option value="moderate">Moderate</option><option value="heavy">Heavy</option></select></label>
          <fieldset className="col-span-2"><legend className="mb-1.5 text-sm text-ink-2">Facility Manager</legend>
            <div className="flex flex-wrap gap-1.5">
              {opts.managers.map((m) => (
                <label key={m.id} className={`flex cursor-pointer items-center gap-2 rounded-lg border px-2.5 py-1.5 text-sm ${mgrs.includes(m.id) ? 'border-brand/60 bg-brand/10' : 'border-line-2'}`}>
                  <input type="checkbox" className="accent-[#E53935]" checked={mgrs.includes(m.id)} onChange={(e) => setMgrs(e.target.checked ? [...mgrs, m.id] : mgrs.filter((x) => x !== m.id))} />{m.name}
                </label>))}
              {opts.managers.length === 0 && <span className="text-xs text-ink-3">No active Facility Managers yet.</span>}
            </div></fieldset>
        </div>
        <div className="space-y-3">
          <div className="text-sm text-ink-2">Location on the estate plan: click the map to place the south-west corner.</div>
          <EstateMap buildings={buildings} mode="level" height={300} plan={opts.plan} ghost={ghost} selectedId={b?.id}
            isDimmed={(o) => o.id === b?.id} onPlanClick={(x, y) => setF((v) => ({ ...v, x: String(x), y: String(y) }))} />
          <div className="grid grid-cols-2 gap-3">
            {field('x', `x (m, 0–${opts.plan.width_m})`, 'number', '1', { min: 0, max: opts.plan.width_m, required: true })}
            {field('y', `y (m, 0–${opts.plan.depth_m})`, 'number', '1', { min: 0, max: opts.plan.depth_m, required: true })}
          </div>
          {ghost && !ghost.ok && <p className="text-xs text-lv-red">This spot overlaps another building or leaves the plan. Pick another spot.</p>}
          <p className="text-xs text-ink-3">The demo estate is a fictional plan in local metres, so positions are x/y rather than latitude/longitude.</p>
          {err && <p className="rounded-lg bg-lv-red/10 px-3 py-2 text-sm text-red-200">{err}</p>}
          <div className="flex justify-end gap-2 pt-1">
            <button type="button" className="btn" onClick={onClose}>Cancel</button>
            <button className="btn btn-primary" disabled={busy || !idOk || (ghost != null && !ghost.ok)}>{busy ? 'Recalculating…' : b ? 'Save changes' : 'Add building'}</button>
          </div>
        </div>
      </form>
    </Modal>
  )
}

function ArchiveDialog({ b, onClose, onDone }: { b: AdminBuildingFull; onClose: () => void; onDone: () => void }) {
  const toast = useToast()
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    try { await api.admin.archiveBuilding(b.id, reason.trim()); onDone() } catch (er) { toast('error', (er as Error).message) }
    setBusy(false)
  }
  return (
    <Modal title={`Archive ${b.id}?`} onClose={onClose} width="max-w-md">
      <form onSubmit={submit} className="space-y-3 text-sm">
        <p className="text-ink-2">{b.name} will leave maps, monitoring and alerts{b.open_alert ? `, and its active ${b.open_alert.severity} alert will be closed with your reason` : ''}. Its {b.reading_count} readings, {b.alert_count} alerts and the audit trail are kept. You can restore it later.</p>
        <label className="block"><span className="mb-1 block text-ink-2">Reason (required)</span>
          <textarea id="archive-reason" className="field h-20 w-full py-2" required minLength={3} maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="For example: shed demolished" /></label>
        <div className="flex justify-end gap-2"><button type="button" className="btn" onClick={onClose}>Cancel</button>
          <button className="btn border-lv-red/60 bg-lv-red/20 text-red-100 hover:bg-lv-red/30" disabled={busy || reason.trim().length < 3}><Archive size={14} />Archive</button></div>
      </form>
    </Modal>
  )
}
