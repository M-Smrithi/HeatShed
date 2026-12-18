import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Ban, CalendarClock, CheckCircle2, ClipboardCheck, Columns3, List, MessageSquare, Play, Plus, RotateCcw, Search, ShieldCheck, X } from 'lucide-react'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { useSim } from '../lib/sim'
import type { ActionStatus, ActionSummary, FixPlan, Priority, VerificationCheck, WorkOrder } from '../lib/types'
import { fmtDayTime, inrShort, fmtDate, fmtDateTime, fmtWall } from '../lib/format'
import { ErrorBox, Loading, Note, PageHeader } from '../components/ui'
import { Modal, useToast } from '../components/overlay'

export const STATUS: Record<ActionStatus, { label: string; color: string }> = {
  todo: { label: 'To do', color: '#A9ADB5' }, reopened: { label: 'Reopened', color: '#FF5252' }, in_progress: { label: 'In progress', color: '#64B5F6' },
  blocked: { label: 'Blocked', color: '#FF8A3D' }, done: { label: 'Done · verify', color: '#B39DDB' }, verified: { label: 'Verified', color: '#3DBE7A' },
  cancelled: { label: 'Cancelled', color: '#70757E' },
}
const PRIO: Record<Priority, string> = { low: '#70757E', medium: '#F2C94C', high: '#FF8A3D', critical: '#FF4D4D' }
const COLUMNS: { key: string; label: string; statuses: ActionStatus[] }[] = [
  { key: 'todo', label: 'To do', statuses: ['todo', 'reopened'] }, { key: 'in_progress', label: 'In progress', statuses: ['in_progress'] },
  { key: 'blocked', label: 'Blocked', statuses: ['blocked'] }, { key: 'done', label: 'Done, awaiting verification', statuses: ['done'] },
  { key: 'verified', label: 'Verified', statuses: ['verified'] },
]

function Chip({ s }: { s: ActionStatus }) {
  const x = STATUS[s]
  return <span className="rounded-md px-1.5 py-0.5 text-[11px] font-medium whitespace-nowrap" style={{ color: x.color, background: `${x.color}17` }}>{x.label}</span>
}
function Prio({ p }: { p: Priority }) {
  return <span className="inline-flex items-center gap-1 text-[11px] text-ink-2 capitalize"><span className="h-1.5 w-1.5 rounded-full" style={{ background: PRIO[p] }} />{p}</span>
}

export default function HeatAction() {
  const { version, buildings, refresh } = useSim()
  const { user } = useAuth()
  const [params, setParams] = useSearchParams()
  const [list, setList] = useState<WorkOrder[] | null>(null)
  const [sum, setSum] = useState<ActionSummary | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [q, setQ] = useState(params.get('q') ?? '')
  const view = params.get('view') === 'list' ? 'list' : 'board'
  const f = { building: params.get('building') ?? '', priority: params.get('priority') ?? '', overdue: params.get('overdue') === '1', mine: params.get('mine') === '1',
    status: params.get('status') ?? '' }
  const open = Number(params.get('action')) || null
  const set = useCallback((patch: Record<string, string | null>) => {
    const n = new URLSearchParams(params)
    for (const [k, v] of Object.entries(patch)) { if (v) n.set(k, v); else n.delete(k) }
    setParams(n, { replace: true })
  }, [params, setParams])
  const load = useCallback(() => {
    Promise.all([api.actions({ building_id: f.building || undefined, priority: f.priority || undefined, overdue: f.overdue, q: q || undefined,
      assignee_id: f.mine ? user?.id : undefined, status: f.status || undefined }), api.actionSummary()])
      .then(([a, s]) => { setList(a); setSum(s); setErr(null) }).catch((e: Error) => setErr(e.message))
  }, [f.building, f.priority, f.overdue, f.mine, f.status, q, user?.id])
  useEffect(() => { const t = setTimeout(load, 200); return () => clearTimeout(t) }, [load, version])

  const newPrefill = params.get('new') === '1' ? { building: params.get('building') ?? '', plan: params.get('plan'), alert: params.get('alert') } : null
  const chips = sum ? [
    { label: 'Open', v: sum.open, patch: { status: 'open', overdue: null }, c: '#F5F5F5' },
    { label: 'Overdue', v: sum.overdue, patch: { overdue: '1', status: null }, c: '#FF4D4D' },
    { label: 'Blocked', v: sum.blocked, patch: { status: 'blocked', overdue: null }, c: STATUS.blocked.color },
    { label: 'Awaiting verification', v: sum.awaiting_verification, patch: { status: 'done', overdue: null }, c: STATUS.done.color },
    { label: 'Verified', v: sum.verified, patch: { status: 'verified', overdue: null }, c: STATUS.verified.color },
  ] : []
  const filtered = !!(f.building || f.priority || f.overdue || f.mine || f.status || q)

  return (
    <div className="space-y-4">
      <PageHeader title="HeatAction" subtitle="Turn decisions into work: work orders from saved plans and alerts, with owners, due dates (plant clock), progress, verification and reopening."
        actions={<button className="btn btn-primary" onClick={() => set({ new: '1' })}><Plus size={15} />New work order</button>} />
      {err && <ErrorBox message={err} />}
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
        {chips.map((c) => (
          <button key={c.label} onClick={() => set(c.patch)} className="panel px-3 py-2.5 text-left hover:border-line-2 hover:bg-white/[0.04]">
            <div className="truncate text-[11px] text-ink-2">{c.label}</div>
            <div className="num text-xl font-semibold" style={{ color: c.v ? c.c : undefined }}>{c.v}</div>
          </button>
        ))}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <label className="relative"><Search size={14} className="absolute top-1/2 left-2.5 -translate-y-1/2 text-ink-3" />
          <input className="field w-56 pl-8" placeholder="Search title, building or #" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search work orders" /></label>
        <select className="field" value={f.building} onChange={(e) => set({ building: e.target.value })} aria-label="Building">
          <option value="">All buildings</option>{buildings.map((b) => <option key={b.id} value={b.id}>{b.id}</option>)}</select>
        <select className="field" value={f.priority} onChange={(e) => set({ priority: e.target.value })} aria-label="Priority">
          <option value="">Any priority</option>{(['critical', 'high', 'medium', 'low'] as Priority[]).map((p) => <option key={p} value={p}>{p}</option>)}</select>
        <label className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={f.mine} onChange={(e) => set({ mine: e.target.checked ? '1' : null })} />Assigned to me</label>
        <label className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={f.overdue} onChange={(e) => set({ overdue: e.target.checked ? '1' : null })} />Overdue</label>
        {filtered && <button className="flex items-center gap-1 text-xs text-hi hover:underline" onClick={() => { setQ(''); set({ building: null, priority: null, overdue: null, mine: null, status: null }) }}><X size={12} />Clear</button>}
        <div className="ml-auto flex rounded-lg border border-line-2 p-0.5 text-sm">
          <button className={`flex items-center gap-1.5 rounded-md px-2.5 py-1 ${view === 'board' ? 'bg-brand text-white' : 'text-ink-2'}`} onClick={() => set({ view: null })}><Columns3 size={14} />Board</button>
          <button className={`flex items-center gap-1.5 rounded-md px-2.5 py-1 ${view === 'list' ? 'bg-brand text-white' : 'text-ink-2'}`} onClick={() => set({ view: 'list' })}><List size={14} />List</button>
        </div>
      </div>
      {!list ? <Loading /> : view === 'board' ? (
        <div className="grid snap-x auto-cols-[minmax(250px,1fr)] grid-flow-col gap-3 overflow-x-auto pb-2">
          {COLUMNS.map((col) => {
            const items = list.filter((a) => col.statuses.includes(a.status))
            return (
              <section key={col.key} className="min-w-0 snap-start rounded-xl border border-line bg-white/[0.02]">
                <header className="flex items-center justify-between border-b border-line px-3 py-2 text-sm"><span className="font-medium">{col.label}</span><span className="num text-xs text-ink-3">{items.length}</span></header>
                <ul className="max-h-[62vh] space-y-2 overflow-auto p-2">
                  {items.map((a) => (
                    <li key={a.id}>
                      <button onClick={() => set({ action: String(a.id) })} className="w-full rounded-lg border border-line bg-card p-2.5 text-left hover:border-line-2">
                        <div className="flex items-start justify-between gap-2"><span className="text-sm leading-snug font-medium">{a.title}</span><Prio p={a.priority} /></div>
                        <div className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] text-ink-2">
                          <span className="font-medium text-ink">#{a.id} · {a.building_id}</span>
                          {a.status === 'reopened' && <Chip s="reopened" />}
                          {a.due_date && <span className={`flex items-center gap-1 ${a.overdue ? 'font-semibold text-lv-red' : ''}`}><CalendarClock size={11} />{a.due_date.slice(5)}{a.overdue ? ' overdue' : ''}</span>}
                          {a.assignee && <span>{a.assignee.name.split(' ').slice(-1)[0]}</span>}
                          {a.applied_to_model && <span className="text-lv-green">in twin</span>}
                        </div>
                      </button>
                    </li>
                  ))}
                  {items.length === 0 && <li className="px-2 py-4 text-center text-xs text-ink-3">Nothing here</li>}
                </ul>
              </section>
            )
          })}
        </div>
      ) : (
        <div className="panel overflow-x-auto">
          <table className="w-full min-w-[820px] text-sm">
            <thead><tr className="border-b border-line text-left text-xs text-ink-3">{['#', 'Work order', 'Building', 'Priority', 'Status', 'Due (plant clock)', 'Assignee', 'Cost'].map((h) => <th key={h} className="px-4 py-2.5 font-normal">{h}</th>)}</tr></thead>
            <tbody>{list.map((a) => (
              <tr key={a.id} onClick={() => set({ action: String(a.id) })} className="cursor-pointer border-b border-line last:border-0 hover:bg-white/[0.03]">
                <td className="num px-4 py-2.5">{a.id}</td><td className="px-4 py-2.5">{a.title}</td><td className="px-4 py-2.5">{a.building_id}</td>
                <td className="px-4 py-2.5"><Prio p={a.priority} /></td><td className="px-4 py-2.5"><Chip s={a.status} /></td>
                <td className={`num px-4 py-2.5 ${a.overdue ? 'font-semibold text-lv-red' : ''}`}>{fmtDate(a.due_date)}{a.overdue ? ' · overdue' : ''}</td>
                <td className="px-4 py-2.5 text-ink-2">{a.assignee?.name ?? '–'}</td><td className="num px-4 py-2.5">{a.estimated_cost != null ? inrShort(a.estimated_cost) : '–'}</td>
              </tr>))}
              {list.length === 0 && <tr><td colSpan={8} className="px-4 py-8 text-center text-ink-3">No work orders match.</td></tr>}</tbody>
          </table>
        </div>
      )}
      <p className="text-xs text-ink-3">Due dates and "overdue" use the plant clock{list?.[0] ? ` (today ${list[0].plant_date})` : ''}, like the alerts. Facility Managers see and work on their own buildings; only Admins verify or cancel.</p>
      {open && <Detail id={open} onClose={() => set({ action: null })} onChanged={() => { load(); void refresh() }} />}
      {newPrefill && <NewOrder prefill={newPrefill} onClose={() => set({ new: null, plan: null, alert: null })}
        onCreated={(a) => { set({ new: null, plan: null, alert: null, action: String(a.id) }); load() }} />}
    </div>
  )
}

function NewOrder({ prefill, onClose, onCreated }: { prefill: { building: string; plan: string | null; alert: string | null }; onClose: () => void; onCreated: (a: WorkOrder) => void }) {
  const { buildings, sim } = useSim()
  const { user, isAdmin } = useAuth()
  const toast = useToast()
  const [bid, setBid] = useState(prefill.building || buildings[0]?.id || '')
  const [plans, setPlans] = useState<FixPlan[]>([])
  const [people, setPeople] = useState<{ id: number; name: string; role: string }[]>([])
  const plantDate = sim?.cursor_ts.slice(0, 10) ?? ''
  const due = useMemo(() => { if (!plantDate) return ''; const d = new Date(plantDate + 'T00:00:00Z'); d.setUTCDate(d.getUTCDate() + 3); return d.toISOString().slice(0, 10) }, [plantDate])
  const [v, setV] = useState({ plan_id: prefill.plan ?? '', title: '', description: '', priority: prefill.alert ? 'high' : 'medium', due_date: '', assignee_id: '' })
  const [busy, setBusy] = useState(false)
  useEffect(() => { if (due && !v.due_date) setV((x) => ({ ...x, due_date: due })) }, [due]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!bid) return
    api.plans(bid).then(setPlans).catch(() => setPlans([]))
    if (isAdmin) api.assignees(bid).then(setPeople).catch(() => setPeople([]))
  }, [bid, isAdmin])
  const plan = plans.find((p) => String(p.id) === v.plan_id)
  async function submit(e: FormEvent) {
    e.preventDefault(); setBusy(true)
    try {
      const a = await api.createAction({ building_id: bid, plan_id: v.plan_id ? Number(v.plan_id) : undefined, alert_id: prefill.alert ? Number(prefill.alert) : undefined,
        title: v.title || undefined, description: v.description || undefined, priority: v.priority, due_date: v.due_date || undefined,
        assignee_id: v.assignee_id ? Number(v.assignee_id) : isAdmin ? undefined : user?.id })
      toast('ok', `Work order #${a.id} created.`); onCreated(a)
    } catch (er) { toast('error', (er as Error).message) }
    setBusy(false)
  }
  return (
    <Modal title="New work order" onClose={onClose} width="max-w-lg">
      <form className="space-y-3 text-sm" onSubmit={submit}>
        {prefill.alert && <p className="rounded-lg bg-lv-red/10 px-3 py-2 text-xs text-red-200">From alert #{prefill.alert}. Without a plan this becomes a heat-control task (water, rest, timing).</p>}
        <label className="block"><span className="mb-1 block text-ink-2">Building</span>
          <select id="wo-building" className="field w-full" value={bid} onChange={(e) => { setBid(e.target.value); setV({ ...v, plan_id: '' }) }}>
            {buildings.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</select></label>
        <label className="block"><span className="mb-1 block text-ink-2">From a saved plan (optional)</span>
          <select id="wo-plan" className="field w-full" value={v.plan_id} onChange={(e) => setV({ ...v, plan_id: e.target.value })}>
            <option value="">No plan: a heat-control or general task</option>
            {plans.map((p) => <option key={p.id} value={p.id}>#{p.id} {p.name} · {inrShort(p.summary.capex)}</option>)}</select>
          {plan && <span className="mt-1 block text-xs text-ink-3">{plan.measure_labels.join(' + ')} · shift WBGT {plan.summary.baseline.shift_mean_wbgt} → {plan.summary.with_fix.shift_mean_wbgt} °C (simulated)</span>}
          {!plans.length && <span className="mt-1 block text-xs text-ink-3">No saved plans for this building. <Link className="text-hi hover:underline" to={`/heatfix?building=${bid}`}>Make one in HeatFix</Link>.</span>}</label>
        <label className="block"><span className="mb-1 block text-ink-2">Title {plan ? '(optional)' : ''}</span>
          <input id="wo-title" className="field w-full" maxLength={140} required={!plan && !prefill.alert} value={v.title} onChange={(e) => setV({ ...v, title: e.target.value })} placeholder={plan ? `Install ${plan.measure_labels.join(' + ').toLowerCase()}` : 'For example: repair louvres on the west wall'} /></label>
        <label className="block"><span className="mb-1 block text-ink-2">Details (optional)</span><textarea className="field h-20 w-full py-2" maxLength={3000} value={v.description} onChange={(e) => setV({ ...v, description: e.target.value })} /></label>
        <div className="grid grid-cols-2 gap-3">
          <label className="block"><span className="mb-1 block text-ink-2">Priority</span>
            <select className="field w-full" value={v.priority} onChange={(e) => setV({ ...v, priority: e.target.value })}>{['low', 'medium', 'high', 'critical'].map((p) => <option key={p}>{p}</option>)}</select></label>
          <label className="block"><span className="mb-1 block text-ink-2">Due (plant clock)</span><input id="wo-due" type="date" className="field w-full" value={v.due_date} onChange={(e) => setV({ ...v, due_date: e.target.value })} /></label>
        </div>
        {isAdmin ? (
          <label className="block"><span className="mb-1 block text-ink-2">Assign to</span>
            <select className="field w-full" value={v.assignee_id} onChange={(e) => setV({ ...v, assignee_id: e.target.value })}>
              <option value="">Unassigned</option>{people.map((p) => <option key={p.id} value={p.id}>{p.name} ({p.role === 'admin' ? 'Admin' : 'Facility Manager'})</option>)}</select></label>
        ) : <p className="text-xs text-ink-3">It will be assigned to you.</p>}
        <div className="flex justify-end gap-2"><button type="button" className="btn" onClick={onClose}>Cancel</button><button className="btn btn-primary" disabled={busy || !bid}>Create</button></div>
      </form>
    </Modal>
  )
}

type Act = 'start' | 'block' | 'complete' | 'verify' | 'reopen' | 'cancel'

function Detail({ id, onClose, onChanged }: { id: number; onClose: () => void; onChanged: () => void }) {
  const { isAdmin } = useAuth()
  const toast = useToast()
  const { version } = useSim()
  const [a, setA] = useState<WorkOrder | null>(null)
  const [check, setCheck] = useState<VerificationCheck | null>(null)
  const [dlg, setDlg] = useState<Act | null>(null)
  const [comment, setComment] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => { api.action(id).then(setA).catch((e: Error) => { toast('error', e.message); onClose() }) }, [id, version]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (a?.status === 'done') api.actionVerification(id).then(setCheck).catch(() => setCheck(null)); else setCheck(null) }, [a?.status, id, version])
  async function act(action: Act, reason?: string, apply?: boolean, pass?: boolean) {
    setBusy(true)
    try { const r = await api.actionTransition(id, action, reason, apply, pass); setA(r); toast('ok', `#${id}: ${STATUS[r.status].label}`); onChanged() }
    catch (e) { toast('error', (e as Error).message) }
    setBusy(false); setDlg(null)
  }
  if (!a) return <Modal title={`Work order #${id}`} onClose={onClose} width="max-w-3xl"><Loading /></Modal>
  const can = (s: ActionStatus[]) => s.includes(a.status)
  return (
    <Modal title={`#${a.id} ${a.title}`} onClose={onClose} width="max-w-3xl">
      <div className="space-y-4 text-sm">
        <div className="flex flex-wrap items-center gap-2"><Chip s={a.status} /><Prio p={a.priority} /><span className="text-ink-2">{a.building_name}</span>
          {a.due_date && <span className={`num text-xs ${a.overdue ? 'font-semibold text-lv-red' : 'text-ink-2'}`}>due {fmtDate(a.due_date)}{a.overdue ? ' · OVERDUE' : ''}</span>}
          {a.assignee && <span className="text-xs text-ink-2">· {a.assignee.name}</span>}</div>
        {a.blocked_reason && a.status === 'blocked' && <p className="rounded-lg bg-lv-orange/10 px-3 py-2 text-xs text-lv-orange">Blocked: {a.blocked_reason}</p>}
        {a.description && <p className="whitespace-pre-wrap text-ink-2">{a.description}</p>}
        {a.measures.length > 0 && (
          <div className="rounded-xl bg-white/[0.03] p-3">
            <div className="font-medium">{a.measure_labels.join(' + ')}</div>
            <div className="mt-1 text-xs text-ink-2">Estimated cost {inrShort(a.estimated_cost)} · expected shift WBGT drop {a.expected?.shift_mean_wbgt_drop} °C ({a.expected?.source})
              {a.plan && <> · from plan <Link className="text-hi hover:underline" to={`/heatfix?building=${a.building_id}&m=${a.measures.join(',')}`}>#{a.plan.id} {a.plan.name}</Link></>}</div>
            {a.applied_to_model && <div className="mt-1 text-xs text-lv-green">Recorded as installed; the building's digital twin was re-run from {fmtDateTime(a.completed_sim_ts)}.</div>}
          </div>
        )}
        {a.status === 'done' && check && <CheckCard c={check} />}
        {a.verification && (
          <div className="rounded-xl border border-lv-green/30 bg-lv-green/[0.06] p-3 text-xs">
            <div className="font-medium text-lv-green">Verified by {a.verified_by} {a.verified_at && `· ${fmtWall(a.verified_at)}`}</div>
            {a.verification.check ? <CheckCard c={a.verification.check} bare /> : <p className="mt-1 text-ink-2">Manual verification.</p>}
            {a.verification.note && <p className="mt-1 text-ink-2">Note: {a.verification.note}</p>}
          </div>
        )}
        <div className="flex flex-wrap gap-2">
          {can(['todo', 'reopened', 'blocked']) && <button className="btn btn-primary" disabled={busy} onClick={() => void act('start')}><Play size={14} />Start</button>}
          {can(['in_progress']) && <button className="btn btn-primary" disabled={busy} onClick={() => setDlg('complete')}><CheckCircle2 size={14} />Mark complete</button>}
          {can(['todo', 'in_progress', 'reopened']) && <button className="btn" disabled={busy} onClick={() => setDlg('block')}><Ban size={14} />Blocked</button>}
          {isAdmin && can(['done']) && <button className="btn btn-primary" disabled={busy} onClick={() => setDlg('verify')}><ShieldCheck size={14} />Verify</button>}
          {can(['done', 'verified']) && <button className="btn" disabled={busy} onClick={() => setDlg('reopen')}><RotateCcw size={14} />Reopen</button>}
          {isAdmin && can(['todo', 'in_progress', 'blocked', 'reopened']) && <button className="btn" disabled={busy} onClick={() => setDlg('cancel')}><X size={14} />Cancel</button>}
          {!isAdmin && can(['done']) && <span className="self-center text-xs text-ink-3">Waiting for an Admin to verify.</span>}
        </div>
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <div><h3 className="mb-2 text-xs font-medium text-ink-3 uppercase">Timeline</h3>
            <ol className="relative max-h-64 space-y-2.5 overflow-auto border-l border-line-2 pl-4">
              {a.events?.map((e) => (
                <li key={e.id} className="relative"><span className="absolute top-1.5 -left-[21px] h-2.5 w-2.5 rounded-full" style={{ background: (STATUS as Record<string, { color: string }>)[e.type]?.color ?? '#E53935' }} />
                  <div className="flex justify-between gap-2"><span className="font-medium">{e.detail}</span><span className="num shrink-0 text-[11px] text-ink-3">{e.sim_ts ? fmtDayTime(e.sim_ts) : ''}</span></div>
                  <div className="text-[11px] text-ink-3">{e.user_email}{e.reason && <> · “{e.reason}”</>}</div></li>))}
            </ol></div>
          <div><h3 className="mb-2 flex items-center gap-1.5 text-xs font-medium text-ink-3 uppercase"><MessageSquare size={12} />Comments ({a.comments?.length ?? 0})</h3>
            <ul className="max-h-52 space-y-2 overflow-auto">{a.comments?.map((c) => (
              <li key={c.id} className="rounded-lg bg-white/[0.03] px-3 py-2"><div className="flex justify-between text-[11px] text-ink-3"><span className="text-ink-2">{c.user_name}</span><span className="num">{c.sim_ts ? fmtDayTime(c.sim_ts) : ''}</span></div><p className="whitespace-pre-wrap">{c.body}</p></li>))}</ul>
            <form className="mt-2 flex gap-2" onSubmit={async (e) => { e.preventDefault(); if (!comment.trim()) return; try { setA(await api.actionComment(id, comment.trim())); setComment('') } catch (er) { toast('error', (er as Error).message) } }}>
              <input id="wo-comment" className="field flex-1" maxLength={2000} placeholder="Add a comment" value={comment} onChange={(e) => setComment(e.target.value)} /><button className="btn">Post</button></form></div>
        </div>
      </div>
      {dlg && <ActDialog a={a} act={dlg} check={check} onClose={() => setDlg(null)} onSubmit={(r, apply, pass) => void act(dlg, r, apply, pass)} />}
    </Modal>
  )
}

function CheckCard({ c, bare = false }: { c: VerificationCheck; bare?: boolean }) {
  const tone = c.state === 'pass' ? 'text-lv-green' : c.state === 'fail' ? 'text-lv-red' : 'text-ink-2'
  return (
    <div className={bare ? 'mt-1' : 'rounded-xl border border-line p-3 text-xs'}>
      {!bare && <div className="mb-1 flex flex-wrap items-center gap-1.5 font-medium"><ClipboardCheck size={14} />Verification check
        <span className="rounded-md border border-[#B39DDB66] bg-[#B39DDB1a] px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-[#B39DDB]">Simulated · not a site inspection</span></div>}
      <p className="mb-1 text-[11px] text-ink-3">Compares two model runs (with and without the measures). A real verification needs an on-site inspection or sensor data.</p>
      {c.state === 'insufficient' || c.state === 'manual' ? <p className="text-ink-2">{c.message}</p> : (
        <>
          <p className={tone}>{c.state === 'pass' ? 'Passes' : 'Does not meet expectations'}: observed drop {c.observed_drop} °C vs expected {c.expected_drop} °C (ratio {c.ratio}; rule: {c.pass_rule}).</p>
          <p className="mt-0.5 text-ink-3">{c.shift_hours} shift hours {c.window && `from ${fmtDateTime(c.window[0])} to ${fmtDateTime(c.window[1])}`}: with measures {c.observed_shift_mean_wbgt} °C, same building without {c.counterfactual_shift_mean_wbgt} °C.</p>
          <p className="mt-0.5 text-[11px] text-ink-3">{c.data_class}</p>
        </>
      )}
    </div>
  )
}

function ActDialog({ a, act, check, onClose, onSubmit }: { a: WorkOrder; act: Act; check: VerificationCheck | null; onClose: () => void; onSubmit: (reason?: string, apply?: boolean, pass?: boolean) => void }) {
  const [reason, setReason] = useState('')
  const [apply, setApply] = useState(a.measures.length > 0)
  const [override, setOverride] = useState(false)
  const needs = act === 'block' || act === 'reopen' || act === 'cancel' || (act === 'verify' && check?.state === 'fail')
  const title = { start: 'Start', block: 'Mark as blocked', complete: 'Mark complete', verify: 'Verify', reopen: 'Reopen', cancel: 'Cancel work order' }[act]
  return (
    <Modal title={`${title} #${a.id}`} onClose={onClose} width="max-w-md">
      <form className="space-y-3 text-sm" onSubmit={(e) => { e.preventDefault(); onSubmit(reason.trim() || undefined, act === 'complete' ? apply : undefined, act === 'verify' && override ? true : undefined) }}>
        {act === 'complete' && a.measures.length > 0 && (
          <label className="flex items-start gap-2 rounded-lg bg-white/[0.03] p-3"><input id="wo-apply" type="checkbox" className="mt-0.5" checked={apply} onChange={(e) => setApply(e.target.checked)} />
            <span>Record the measures as installed on {a.building_id}. The digital twin re-runs from the plant clock with them in place, so the verification check can compare against the same building without them.</span></label>
        )}
        {act === 'verify' && check && <CheckCard c={check} />}
        {act === 'verify' && check?.state === 'insufficient' && <p className="text-xs text-lv-orange">Advance the plant clock first.</p>}
        {act === 'verify' && check?.state === 'fail' && (
          <label className="flex items-start gap-2 text-xs"><input type="checkbox" checked={override} onChange={(e) => setOverride(e.target.checked)} />Verify anyway because site evidence supports it (reason required).</label>
        )}
        {(needs || act === 'verify' || act === 'complete') && (
          <label className="block"><span className="mb-1 block text-ink-2">{needs ? 'Reason (required)' : 'Note (optional)'}</span>
            <textarea id="wo-reason" className="field h-20 w-full py-2" required={needs} maxLength={1000} value={reason} onChange={(e) => setReason(e.target.value)} /></label>
        )}
        <Note>Recorded with your name, the real time and the plant-clock time.</Note>
        <div className="flex justify-end gap-2"><button type="button" className="btn" onClick={onClose}>Back</button>
          <button className="btn btn-primary" disabled={(act === 'verify' && (check?.state === 'insufficient' || (check?.state === 'fail' && !override)))}>Confirm</button></div>
      </form>
    </Modal>
  )
}
