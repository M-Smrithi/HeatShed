import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import { Activity, BrainCircuit, Building2, Database, Radio, KeyRound, Plus, RotateCcw, Search, ShieldCheck, Users } from 'lucide-react'
import { api } from '../lib/api'
import { roleLabel, useAuth } from '../lib/auth'
import { useSim } from '../lib/sim'
import type { AuditEntry, SystemStatus, User } from '../lib/types'
import { fmtDayTime, fmtWall } from '../lib/format'
import { Confirm, Modal, useToast } from '../components/overlay'
import { ErrorBox, Loading, PageHeader, Panel, Stat } from '../components/ui'
import { AdminBuildings } from '../components/AdminBuildings'
import { AdminDevices } from '../components/AdminDevices'
import { AdminML } from '../components/AdminML'
import { useSearchParams } from 'react-router-dom'

type Tab = 'users' | 'buildings' | 'devices' | 'ml' | 'audit' | 'system'
type AdminBuilding = Awaited<ReturnType<typeof api.admin.buildings>>[number]

const wall = fmtWall

function RoleChip({ role }: { role: string }) {
  return <span className={`rounded-md px-2 py-0.5 text-xs font-medium whitespace-nowrap ${role === 'admin' ? 'bg-brand/15 text-hi' : 'bg-lv-orange/15 text-lv-orange'}`}>{roleLabel(role)}</span>
}
function ActiveChip({ on }: { on: boolean }) {
  return <span className={`rounded-md px-2 py-0.5 text-xs ${on ? 'bg-lv-green/15 text-lv-green' : 'bg-white/5 text-ink-3'}`}>{on ? 'Active' : 'Deactivated'}</span>
}

// ---------------- Users ----------------
function UsersTab({ buildings }: { buildings: AdminBuilding[] }) {
  const { user: me } = useAuth()
  const toast = useToast()
  const [users, setUsers] = useState<User[] | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [creating, setCreating] = useState(false)
  const [assigning, setAssigning] = useState<User | null>(null)
  const [resetting, setResetting] = useState<User | null>(null)
  const [confirm, setConfirm] = useState<{ title: string; msg: string; label: string; run: () => Promise<unknown> } | null>(null)
  const load = useCallback(() => api.admin.users().then(setUsers).catch((e: Error) => setErr(e.message)), [])
  useEffect(() => { void load() }, [load])

  async function act(fn: () => Promise<unknown>, ok: string) {
    try { await fn(); toast('ok', ok); await load() } catch (e) { toast('error', (e as Error).message) }
  }

  if (err) return <ErrorBox message={err} />
  if (!users) return <Loading />
  return (
    <Panel title={`Users (${users.length})`} icon={<Users size={16} />} bodyClass="p-0"
      actions={<button className="btn btn-primary" onClick={() => setCreating(true)}><Plus size={15} />Add user</button>}>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[760px] text-sm">
          <thead><tr className="border-b border-line text-left text-xs text-ink-3">
            {['User', 'Role', 'Status', 'Buildings', 'Last sign-in', ''].map((h) => <th key={h} className="px-4 py-2.5 font-normal">{h}</th>)}
          </tr></thead>
          <tbody>
            {users.map((u) => (
              <tr key={u.id} className="border-b border-line last:border-0">
                <td className="px-4 py-3"><div className="font-medium">{u.name}{u.id === me?.id && <span className="ml-2 text-xs text-ink-3">(you)</span>}{u.is_demo && <span className="ml-2 rounded bg-white/5 px-1.5 text-[10px] text-ink-3">DEMO</span>}</div><div className="text-xs text-ink-2">{u.email}</div></td>
                <td className="px-4 py-3"><RoleChip role={u.role} /></td>
                <td className="px-4 py-3"><ActiveChip on={u.is_active} /></td>
                <td className="px-4 py-3 text-ink-2">{u.role === 'admin' ? 'All' : u.building_ids.length ? u.building_ids.join(', ') : 'None'}</td>
                <td className="px-4 py-3 text-xs text-ink-2">{wall(u.last_login_at)}</td>
                <td className="px-4 py-3">
                  <div className="flex flex-wrap justify-end gap-1.5">
                    {u.role === 'manager' && <button className="btn h-8 text-xs" onClick={() => setAssigning(u)}><Building2 size={13} />Buildings</button>}
                    <button className="btn h-8 text-xs" onClick={() => setResetting(u)}><KeyRound size={13} />Password</button>
                    {u.id !== me?.id && (
                      <button className="btn h-8 text-xs" onClick={() => setConfirm({
                        title: `Change role for ${u.name}?`, label: `Make ${u.role === 'admin' ? 'Facility Manager' : 'Admin'}`,
                        msg: u.role === 'admin' ? 'They will lose access to user management, settings and simulation controls.' : 'They will get full access, including user management.',
                        run: () => api.admin.updateUser(u.id, { role: u.role === 'admin' ? 'manager' : 'admin' }),
                      })}>{u.role === 'admin' ? 'Make manager' : 'Make admin'}</button>
                    )}
                    {u.id !== me?.id && (
                      <button className={`btn h-8 text-xs ${u.is_active ? 'text-red-200' : ''}`} onClick={() => setConfirm({
                        title: `${u.is_active ? 'Deactivate' : 'Reactivate'} ${u.name}?`, label: u.is_active ? 'Deactivate' : 'Reactivate',
                        msg: u.is_active ? 'They will be signed out everywhere and will not be able to sign in.' : 'They will be able to sign in again.',
                        run: () => api.admin.updateUser(u.id, { is_active: !u.is_active }),
                      })}>{u.is_active ? 'Deactivate' : 'Reactivate'}</button>
                    )}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {creating && <CreateUser buildings={buildings} onClose={() => setCreating(false)} onDone={async () => { setCreating(false); toast('ok', 'User created.'); await load() }} />}
      {assigning && <AssignBuildings user={assigning} buildings={buildings} onClose={() => setAssigning(null)}
        onSave={(ids) => act(() => api.admin.setBuildings(assigning.id, ids), 'Building assignments saved.').then(() => setAssigning(null))} />}
      {resetting && <ResetPassword user={resetting} onClose={() => setResetting(null)}
        onSave={(pw) => act(() => api.admin.resetPassword(resetting.id, pw), `Password changed for ${resetting.name}. Their sessions were signed out.`).then(() => setResetting(null))} />}
      {confirm && <Confirm title={confirm.title} message={confirm.msg} confirmLabel={confirm.label} danger
        onCancel={() => setConfirm(null)} onConfirm={() => { const c = confirm; setConfirm(null); void act(c.run, 'Saved.') }} />}
    </Panel>
  )
}

function CreateUser({ buildings, onClose, onDone }: { buildings: AdminBuilding[]; onClose: () => void; onDone: () => void }) {
  const [f, setF] = useState({ name: '', email: '', role: 'manager', password: '' })
  const [ids, setIds] = useState<string[]>([])
  const [err, setErr] = useState<string | null>(null)
  async function submit(e: FormEvent) {
    e.preventDefault(); setErr(null)
    try { await api.admin.createUser({ ...f, building_ids: f.role === 'manager' ? ids : [] }); onDone() } catch (x) { setErr((x as Error).message) }
  }
  return (
    <Modal title="Add user" onClose={onClose}>
      <form className="space-y-3" onSubmit={submit}>
        {err && <ErrorBox message={err} />}
        <label className="block text-sm"><span className="mb-1 block text-ink-2">Full name</span><input id="nu-name" className="field w-full" required minLength={2} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
        <label className="block text-sm"><span className="mb-1 block text-ink-2">Email</span><input id="nu-email" type="email" className="field w-full" required value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></label>
        <label className="block text-sm"><span className="mb-1 block text-ink-2">Role</span>
          <select className="field w-full" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}><option value="manager">Facility Manager</option><option value="admin">Admin</option></select></label>
        <label className="block text-sm"><span className="mb-1 block text-ink-2">Temporary password (at least 10 characters)</span><input id="nu-pw" type="text" className="field w-full" required minLength={10} value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} /></label>
        {f.role === 'manager' && <BuildingChecklist buildings={buildings} value={ids} onChange={setIds} />}
        <div className="flex justify-end gap-2 pt-2"><button type="button" className="btn" onClick={onClose}>Cancel</button><button className="btn btn-primary">Create user</button></div>
      </form>
    </Modal>
  )
}

function BuildingChecklist({ buildings, value, onChange }: { buildings: AdminBuilding[]; value: string[]; onChange: (v: string[]) => void }) {
  return (
    <fieldset>
      <legend className="mb-1.5 text-sm text-ink-2">Assigned buildings</legend>
      <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-3">
        {buildings.filter((b) => b.is_active).map((b) => (
          <label key={b.id} className={`flex cursor-pointer items-center gap-2 rounded-lg border px-2.5 py-1.5 text-sm ${value.includes(b.id) ? 'border-brand/60 bg-brand/10' : 'border-line-2'}`}>
            <input type="checkbox" className="accent-[#E53935]" checked={value.includes(b.id)}
              onChange={(e) => onChange(e.target.checked ? [...value, b.id] : value.filter((x) => x !== b.id))} />
            <span className="truncate">{b.id}</span>
          </label>
        ))}
      </div>
    </fieldset>
  )
}

function AssignBuildings({ user, buildings, onClose, onSave }: { user: User; buildings: AdminBuilding[]; onClose: () => void; onSave: (ids: string[]) => void }) {
  const [ids, setIds] = useState(user.building_ids)
  return (
    <Modal title={`Buildings for ${user.name}`} onClose={onClose}>
      <BuildingChecklist buildings={buildings} value={ids} onChange={setIds} />
      <div className="mt-4 flex justify-end gap-2"><button className="btn" onClick={onClose}>Cancel</button><button className="btn btn-primary" onClick={() => onSave(ids)}>Save</button></div>
    </Modal>
  )
}

function ResetPassword({ user, onClose, onSave }: { user: User; onClose: () => void; onSave: (pw: string) => void }) {
  const [pw, setPw] = useState('')
  return (
    <Modal title={`New password for ${user.name}`} onClose={onClose} width="max-w-md">
      <form onSubmit={(e) => { e.preventDefault(); onSave(pw) }}>
        <input id="reset-pw" className="field w-full" minLength={10} required value={pw} onChange={(e) => setPw(e.target.value)} placeholder="At least 10 characters" />
        <p className="mt-2 text-xs text-ink-3">They will be signed out of all sessions.</p>
        <div className="mt-4 flex justify-end gap-2"><button type="button" className="btn" onClick={onClose}>Cancel</button><button className="btn btn-primary">Set password</button></div>
      </form>
    </Modal>
  )
}

// ---------------- Buildings ----------------
// ---------------- Audit ----------------
function AuditTab() {
  const [data, setData] = useState<{ entries: AuditEntry[]; actions: string[] } | null>(null)
  const [action, setAction] = useState('')
  const [q, setQ] = useState('')
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => {
    const t = setTimeout(() => api.admin.audit({ action, q, limit: 300 }).then(setData).catch((e: Error) => setErr(e.message)), 250)
    return () => clearTimeout(t)
  }, [action, q])
  return (
    <Panel title="Activity log" icon={<Activity size={16} />} bodyClass="p-0"
      actions={<div className="flex flex-wrap gap-2">
        <label className="relative"><Search size={14} className="absolute top-1/2 left-2.5 -translate-y-1/2 text-ink-3" />
          <input className="field w-48 pl-8" placeholder="Search user or object" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search activity" /></label>
        <select className="field" value={action} onChange={(e) => setAction(e.target.value)} aria-label="Action">
          <option value="">All actions</option>{data?.actions.map((a) => <option key={a} value={a}>{a.replaceAll('_', ' ')}</option>)}</select>
      </div>}>
      {err && <div className="p-4"><ErrorBox message={err} /></div>}
      {!data ? <Loading /> : (
        <div className="max-h-[62vh] overflow-auto">
          <table className="w-full min-w-[760px] text-sm">
            <thead className="sticky top-0 bg-card"><tr className="border-b border-line text-left text-xs text-ink-3">
              {['When', 'Plant clock', 'User', 'Action', 'Object', 'Details'].map((h) => <th key={h} className="px-4 py-2.5 font-normal">{h}</th>)}</tr></thead>
            <tbody>
              {data.entries.map((e) => (
                <tr key={e.id} className="border-b border-line last:border-0">
                  <td className="px-4 py-2 text-xs whitespace-nowrap text-ink-2">{wall(e.ts)}</td>
                  <td className="num px-4 py-2 text-xs text-ink-3">{e.sim_ts ? fmtDayTime(e.sim_ts) : '–'}</td>
                  <td className="px-4 py-2">{e.user_email ?? <span className="text-ink-3">anonymous</span>}</td>
                  <td className="px-4 py-2"><span className={`rounded px-1.5 py-0.5 text-xs ${e.action.includes('fail') || e.action.includes('deactivate') || e.action.includes('blocked') ? 'bg-lv-red/15 text-red-200' : 'bg-white/5'}`}>{e.action.replaceAll('_', ' ')}</span></td>
                  <td className="px-4 py-2 text-ink-2">{e.object_type ? `${e.object_type} ${e.object_id ?? ''}` : '–'}</td>
                  <td className="max-w-[320px] truncate px-4 py-2 text-xs text-ink-3" title={JSON.stringify(e.detail)}>{Object.entries(e.detail).map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(', ') : String(v)}`).join(' · ') || '–'}</td>
                </tr>
              ))}
              {data.entries.length === 0 && <tr><td colSpan={6} className="px-4 py-8 text-center text-ink-3">No matching activity.</td></tr>}
            </tbody>
          </table>
        </div>
      )}
      <p className="border-t border-line px-4 py-2.5 text-xs text-ink-3">Read-only. Single-hour clock steps are not logged; resets, 6-hour jumps and all user, alert and settings changes are.</p>
    </Panel>
  )
}

// ---------------- System ----------------
function SystemTab() {
  const toast = useToast()
  const { reset } = useSim()
  const [s, setS] = useState<SystemStatus | null>(null)
  const [confirm, setConfirm] = useState(false)
  const load = useCallback(() => api.admin.system().then(setS).catch((e: Error) => toast('error', e.message)), [toast])
  useEffect(() => { void load() }, [load])
  if (!s) return <Loading />
  const up = `${Math.floor(s.uptime_s / 3600)} h ${Math.floor((s.uptime_s % 3600) / 60)} min`
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Backend" value={<span className="text-lv-green">OK</span>} sub={`Up ${up} · v${s.app_version}`} />
        <Stat label="Database" value={s.database.integrity === 'ok' ? <span className="text-lv-green">OK</span> : s.database.integrity} sub={`${s.database.path} · ${s.database.size_kb.toLocaleString('en-IN')} KB`} />
        <Stat label="Schema version" value={s.database.schema_version} sub={s.database.schema_version === s.database.latest_schema_version ? 'Up to date' : `Latest is ${s.database.latest_schema_version}`} />
        <Stat label="Plant clock" value={fmtDayTime(s.simulation.cursor_ts).split(' ').slice(-1)[0]} sub={fmtDayTime(s.simulation.cursor_ts)} />
      </div>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Panel title="Records" icon={<Database size={16} />}>
          <dl className="grid grid-cols-2 gap-2 text-sm">
            {Object.entries(s.counts).map(([k, v]) => <div key={k} className="flex justify-between rounded-lg bg-white/[0.03] px-3 py-2"><dt className="capitalize text-ink-2">{k.replace('_', ' ')}</dt><dd className="num">{v.toLocaleString()}</dd></div>)}
          </dl>
        </Panel>
        <Panel title="Demo controls" icon={<RotateCcw size={16} />}>
          <p className="text-sm text-ink-2">Reset the plant clock to 06:00 on 17 March and rebuild alert history. Users, buildings and the activity log are kept.</p>
          <button className="btn btn-primary mt-4" onClick={() => setConfirm(true)}><RotateCcw size={15} />Reset demo scenario</button>
        </Panel>
      </div>
      {confirm && <Confirm title="Reset the demo scenario?" danger confirmLabel="Reset" message="Any running scenario stops, the simulated world returns to the baseline, and alerts are rebuilt from 06:00 on 17 March."
        onCancel={() => setConfirm(false)} onConfirm={async () => { setConfirm(false); await reset(); toast('ok', 'Demo scenario reset.'); await load() }} />}
    </div>
  )
}

export default function Admin() {
  const [params, setParams] = useSearchParams()
  const tab = (['users', 'buildings', 'devices', 'ml', 'audit', 'system'].includes(params.get('tab') ?? '') ? params.get('tab') : 'users') as Tab
  const setTab = (t: Tab) => setParams(t === 'users' ? {} : { tab: t }, { replace: true })
  const [buildings, setBuildings] = useState<AdminBuilding[]>([])
  const [users, setUsers] = useState<User[]>([])
  const { openAlerts } = useSim()
  const reload = useCallback(async () => {
    const [b, u] = await Promise.all([api.admin.buildings({ status: 'all' }), api.admin.users()])
    setBuildings(b); setUsers(u)
  }, [])
  useEffect(() => { void reload() }, [reload, tab])
  const tabs = useMemo(() => [
    ['users', 'Users', Users], ['buildings', 'Buildings', Building2], ['devices', 'Devices', Radio], ['ml', 'ML models', BrainCircuit],
    ['audit', 'Activity log', Activity], ['system', 'System', Database],
  ] as const, [])
  return (
    <div>
      <PageHeader title="Admin workspace" subtitle="Manage people, buildings and the platform. Every change here is checked on the server and recorded in the activity log." />
      <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Registered users" value={users.length} chip={<Users size={15} className="text-ink-3" />} />
        <Stat label="Active users" value={users.filter((u) => u.is_active).length} chip={<ShieldCheck size={15} className="text-ink-3" />} sub={`${users.filter((u) => u.role === 'admin' && u.is_active).length} admins`} />
        <Stat label="Active buildings" value={buildings.filter((b) => b.is_active).length} sub={`${buildings.length} in total`} chip={<Building2 size={15} className="text-ink-3" />} />
        <Stat label="Open alerts" value={openAlerts.length} sub={`${openAlerts.filter((a) => a.needs_acknowledgement).length} need acknowledgement`} />
      </div>
      <div className="mb-4 flex gap-1 overflow-x-auto border-b border-line" role="tablist">
        {tabs.map(([k, label, Icon]) => (
          <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}
            className={`-mb-px flex items-center gap-2 border-b-2 px-4 py-2.5 text-sm whitespace-nowrap ${tab === k ? 'border-brand text-ink' : 'border-transparent text-ink-2 hover:text-ink'}`}>
            <Icon size={15} />{label}
          </button>
        ))}
      </div>
      {tab === 'users' && <UsersTab buildings={buildings} />}
      {tab === 'buildings' && <AdminBuildings onChanged={reload} />}
      {tab === 'devices' && <AdminDevices />}
      {tab === 'ml' && <AdminML />}
      {tab === 'audit' && <AuditTab />}
      {tab === 'system' && <SystemTab />}
    </div>
  )
}
