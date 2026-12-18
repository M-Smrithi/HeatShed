import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import { useSearchParams } from 'react-router-dom'
import { ArrowUpCircle, CheckCircle2, CloudSun, MessageSquare, RotateCcw, Search, ShieldAlert, Siren, UserPlus, X } from 'lucide-react'
import { api } from '../lib/api'
import { useSim } from '../lib/sim'
import { useAuth } from '../lib/auth'
import type { AlertFull, Severity, Workflow } from '../lib/types'
import { c1, fmtDayTime } from '../lib/format'
import { ErrorBox, Note, PageHeader, Panel } from '../components/ui'
import { Modal, useToast } from '../components/overlay'
import { Link } from 'react-router-dom'

export const SEVERITY: Record<Severity | 'low', { label: string; color: string }> = {
  low: { label: 'Low', color: '#A9ADB5' },
  medium: { label: 'Medium', color: '#F2C94C' },
  high: { label: 'High', color: '#FF8A3D' },
  critical: { label: 'Critical', color: '#FF4D4D' },
}
const WORKFLOW: Record<Workflow, { label: string; color: string }> = {
  open: { label: 'Open', color: '#FF5252' },
  acknowledged: { label: 'Acknowledged', color: '#64B5F6' },
  assigned: { label: 'Assigned', color: '#B39DDB' },
  escalated: { label: 'Escalated', color: '#FF8A3D' },
  resolved: { label: 'Resolved', color: '#3DBE7A' },
  reopened: { label: 'Reopened', color: '#FF5252' },
}
const EVENT_LABEL: Record<string, string> = {
  opened: 'Opened', level_raised: 'Severity raised', level_lowered: 'Severity lowered', condition_cleared: 'Condition cleared',
  acknowledged: 'Acknowledged', assigned: 'Assigned', escalated: 'Escalated', resolved: 'Resolved', reopened: 'Reopened', closed: 'Closed',
}

export function SeverityBadge({ severity, size = 'md' }: { severity: Severity | 'low'; size?: 'sm' | 'md' }) {
  const s = SEVERITY[severity]
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full font-medium whitespace-nowrap ${size === 'sm' ? 'px-2 py-0.5 text-[11px]' : 'px-2.5 py-1 text-xs'}`}
      style={{ background: `${s.color}1f`, color: s.color, boxShadow: `inset 0 0 0 1px ${s.color}40` }}>
      <span className="h-1.5 w-1.5 rounded-full" style={{ background: s.color }} />{s.label}
    </span>
  )
}
function WorkflowChip({ w }: { w: Workflow }) {
  const x = WORKFLOW[w]
  return <span className="rounded-md px-1.5 py-0.5 text-[11px] font-medium whitespace-nowrap" style={{ color: x.color, background: `${x.color}17` }}>{x.label}</span>
}
function SimChip() {
  return <span title="Created by the alert engine from SIMULATED readings. Not a real incident." className="rounded-md bg-[#B39DDB14] px-1.5 py-0.5 text-[10.5px] font-semibold tracking-wide whitespace-nowrap text-[#B39DDB] ring-1 ring-[#B39DDB33] ring-inset">SIMULATED EVENT</span>
}

type Action = 'escalate' | 'resolve' | 'reopen' | 'assign'
const FILTER_KEYS = ['status', 'workflow', 'severity', 'building', 'q'] as const

export default function HeatAlert() {
  const { version, refresh, summary, buildings, setSelectedId } = useSim()
  const { user, isAdmin } = useAuth()
  const toast = useToast()
  const [params, setParams] = useSearchParams()
  const f = Object.fromEntries(FILTER_KEYS.map((k) => [k, params.get(k) ?? ''])) as Record<(typeof FILTER_KEYS)[number], string>
  const selected = Number(params.get('alert')) || null
  const [list, setList] = useState<AlertFull[]>([])
  const [detail, setDetail] = useState<AlertFull | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [dialog, setDialog] = useState<Action | null>(null)
  const [q, setQ] = useState(f.q)

  const set = useCallback((patch: Record<string, string | null>) => {
    const next = new URLSearchParams(params)
    for (const [k, v] of Object.entries(patch)) { if (v) next.set(k, v); else next.delete(k) }
    setParams(next, { replace: true })
  }, [params, setParams])

  useEffect(() => { const t = setTimeout(() => { if (q !== f.q) set({ q }) }, 300); return () => clearTimeout(t) }, [q]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    api.alertList({ status: f.status || undefined, workflow: f.workflow || undefined, severity: f.severity || undefined, building_id: f.building || undefined, q: f.q || undefined })
      .then((a) => { setList(a); setErr(null) }).catch((e: Error) => setErr(e.message))
  }, [f.status, f.workflow, f.severity, f.building, f.q, version])

  const selId = selected ?? list[0]?.id ?? null
  useEffect(() => {
    if (!selId) { setDetail(null); return }
    api.alert(selId).then(setDetail).catch((e: Error) => { setDetail(null); setErr(e.message) })
  }, [selId, version])

  async function run(fn: () => Promise<AlertFull>, ok: string) {
    setBusy(true)
    try { const a = await fn(); setDetail(a); toast('ok', ok); await refresh() } catch (e) { toast('error', (e as Error).message) }
    setBusy(false)
  }

  const chips = useMemo(() => summary ? [
    { label: 'Active now', value: summary.active, patch: { status: 'open', workflow: null, severity: null }, color: '#FF5252' },
    { label: 'Need acknowledgement', value: summary.needs_acknowledgement, patch: { status: 'open', workflow: 'open', severity: null }, color: '#FF5252' },
    { label: 'Critical now', value: summary.active_critical, patch: { status: 'open', severity: 'critical', workflow: null }, color: SEVERITY.critical.color },
    { label: 'High now', value: summary.active_high, patch: { status: 'open', severity: 'high', workflow: null }, color: SEVERITY.high.color },
    { label: 'Medium now', value: summary.active_medium, patch: { status: 'open', severity: 'medium', workflow: null }, color: SEVERITY.medium.color },
    { label: 'Escalated', value: summary.escalated, patch: { status: null, workflow: 'escalated', severity: null }, color: WORKFLOW.escalated.color },
    { label: 'Unresolved', value: summary.unresolved, patch: { status: null, workflow: 'unresolved', severity: null }, color: '#A9ADB5' },
    { label: 'Resolved', value: summary.resolved, patch: { status: null, workflow: 'resolved', severity: null }, color: WORKFLOW.resolved.color },
  ] : [], [summary])
  const filtered = FILTER_KEYS.some((k) => f[k])
  const adv = summary?.outdoor_advisory

  return (
    <div>
      <PageHeader title="HeatAlert" subtitle="Rule-based alerts from estimated indoor WBGT and indoor air temperature. A level must hold for 2 readings in a row, so single spikes are ignored. One alert per building per heat episode." />
      {err && <div className="mb-4"><ErrorBox message={err} /></div>}

      <div className="mb-4 grid grid-cols-2 gap-2 sm:grid-cols-4 xl:grid-cols-8">
        {chips.map((c) => (
          <button key={c.label} onClick={() => set({ ...c.patch, alert: null })}
            className="panel px-3 py-2.5 text-left transition-colors hover:border-line-2 hover:bg-white/[0.04]">
            <div className="truncate text-[11px] text-ink-2">{c.label}</div>
            <div className="num text-xl font-semibold" style={{ color: c.value ? c.color : undefined }}>{c.value}</div>
          </button>
        ))}
      </div>

      {adv && (
        <div className="mb-4 flex flex-wrap items-center gap-3 rounded-xl border border-lv-yellow/30 bg-lv-yellow/[0.06] px-4 py-2.5 text-sm">
          <CloudSun size={17} className="text-lv-yellow" />
          <span className="font-medium">Outdoor heat advisory · <SeverityBadge severity={adv.severity} size="sm" /></span>
          <span className="text-ink-2">{adv.trigger.explanation}</span>
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[420px_minmax(0,1fr)]">
        <Panel title={`Alerts (${list.length})`} icon={<Siren size={16} />} bodyClass="p-2"
          actions={filtered ? <button className="flex items-center gap-1 text-xs text-hi hover:underline" onClick={() => { setQ(''); set({ status: null, workflow: null, severity: null, building: null, q: null, alert: null }) }}><X size={12} />Clear filters</button> : undefined}>
          <div className="mb-2 grid grid-cols-2 gap-1.5 px-1">
            <label className="relative col-span-2"><Search size={14} className="absolute top-1/2 left-2.5 -translate-y-1/2 text-ink-3" />
              <input className="field w-full pl-8" placeholder="Search building or alert #" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search alerts" /></label>
            <select className="field" value={f.status} onChange={(e) => set({ status: e.target.value, alert: null })} aria-label="Condition">
              <option value="">Any condition</option><option value="open">Condition active</option><option value="closed">Condition cleared</option></select>
            <select className="field" value={f.workflow} onChange={(e) => set({ workflow: e.target.value, alert: null })} aria-label="Workflow">
              <option value="">Any workflow</option><option value="unresolved">Unresolved</option>
              {Object.entries(WORKFLOW).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}</select>
            <select className="field" value={f.severity} onChange={(e) => set({ severity: e.target.value, alert: null })} aria-label="Severity">
              <option value="">Any severity</option><option value="critical">Critical</option><option value="high">High</option><option value="medium">Medium</option></select>
            <select className="field" value={f.building} onChange={(e) => set({ building: e.target.value, alert: null })} aria-label="Building">
              <option value="">All buildings</option>{buildings.map((b) => <option key={b.id} value={b.id}>{b.id}</option>)}</select>
          </div>
          {list.length === 0 && <p className="p-3 text-sm text-ink-3">{filtered ? 'No alerts match these filters.' : 'No alerts yet. Advance the clock into the afternoon.'}</p>}
          <ul className="max-h-[62vh] space-y-1 overflow-auto">
            {list.map((a) => (
              <li key={a.id}>
                <button onClick={() => set({ alert: String(a.id) })} className={`w-full rounded-lg border px-3 py-2.5 text-left text-sm transition-colors ${selId === a.id ? 'border-brand/60 bg-brand/10' : 'border-transparent hover:bg-white/5'}`}>
                  <div className="flex items-center justify-between gap-2">
                    <span className="min-w-0 truncate font-medium">#{a.id} · {a.building_id} <span className="font-normal text-ink-2">{a.building_name.replace(/^Shed \S+ /, '')}</span></span>
                    <span className="flex items-center gap-1.5">{a.current_severity && a.current_severity !== a.severity && <span className="text-[10.5px] text-ink-3">now {SEVERITY[a.current_severity].label}</span>}<SeverityBadge severity={a.severity} size="sm" /></span>
                  </div>
                  <div className="mt-1 flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs text-ink-2">
                    <WorkflowChip w={a.workflow} />
                    <span className={a.condition_active ? 'text-lv-red' : 'text-ink-3'}>{a.condition_active ? '● condition active' : 'cleared'}</span>
                    <span className="num">{fmtDayTime(a.opened_ts)}</span>
                    {a.scenario_id && <span className="text-lv-orange">scenario #{a.scenario_id}</span>}
                  </div>
                </button>
              </li>
            ))}
          </ul>
        </Panel>

        {detail && (
          <div className="space-y-4">
            <Panel title={`Alert #${detail.id} · ${detail.building_name}`} icon={<ShieldAlert size={16} />}
              actions={<div className="flex flex-wrap items-center justify-end gap-1.5"><SimChip /><WorkflowChip w={detail.workflow} />
                {detail.current_severity && detail.current_severity !== detail.severity && <span className="text-xs text-ink-2">now {SEVERITY[detail.current_severity].label} · peak</span>}<SeverityBadge severity={detail.severity} /></div>}>
              {detail.building_archived && <p className="mb-2 text-xs text-ink-3">This building has been archived. Its alert history is kept.</p>}
              <p className="text-sm leading-relaxed">{detail.trigger.explanation}</p>
              <div className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-4">
                {[['WBGT est', detail.trigger.wbgt_est], ['Indoor air est', detail.trigger.t_in], ['Globe est', detail.trigger.t_globe_est], ['Outdoor', detail.trigger.t_out]].map(([k, v]) => (
                  <div key={k as string} className="rounded-lg bg-white/[0.03] px-3 py-2"><div className="text-[11px] text-ink-3">{k}</div><div className="num text-lg font-semibold">{c1(v as number)} °C</div></div>
                ))}
              </div>
              <div className="mt-3 flex flex-wrap gap-2 text-xs text-ink-2">
                <span className="rounded-md bg-white/[0.04] px-2 py-1">Rule: {detail.rule === 'wbgt' ? `WBGT estimate (${detail.trigger.workload_class} work)` : 'indoor air temperature'}</span>
                <span className="rounded-md bg-white/[0.04] px-2 py-1">Threshold <span className="num text-ink">{c1(detail.trigger.threshold)} °C</span></span>
                <span className="rounded-md bg-white/[0.04] px-2 py-1">Peak WBGT est <span className="num text-ink">{c1(detail.peak_wbgt_est)} °C</span></span>
                <span className="rounded-md bg-white/[0.04] px-2 py-1">Demo thresholds, not a safety standard</span>
              </div>
            </Panel>

            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
              <Panel title="Response">
                <ol className="list-decimal space-y-1.5 pl-5 text-sm">{detail.recommended_actions.map((a) => <li key={a}>{a}</li>)}</ol>
                <div className="mt-3"><Note>{detail.actions_note ?? ''}</Note></div>
                <dl className="mt-4 grid grid-cols-2 gap-2 border-t border-line pt-4 text-xs">
                  <div><dt className="text-ink-3">Acknowledged</dt><dd>{detail.acknowledged_by ? `${detail.acknowledged_by}, ${fmtDayTime(detail.acknowledged_ts!)}` : '–'}</dd></div>
                  <div><dt className="text-ink-3">Assigned to</dt><dd>{detail.assignee ? `${detail.assignee.name}, ${fmtDayTime(detail.assigned_at!)}` : '–'}</dd></div>
                  <div className="col-span-2"><dt className="text-ink-3">Resolution</dt><dd>{detail.workflow === 'resolved' ? `${detail.resolved_by}, ${fmtDayTime(detail.resolved_at!)}: ${detail.resolution_reason ?? ''}` : '–'}</dd></div>
                </dl>
                <div className="mt-4 flex flex-wrap gap-2">
                  {detail.needs_acknowledgement && <button className="btn btn-primary" disabled={busy} onClick={() => void run(() => api.ackAlert(detail.id), `Alert #${detail.id} acknowledged.`)}><CheckCircle2 size={15} />Acknowledge</button>}
                  {detail.workflow !== 'resolved' && <>
                    <button className="btn" disabled={busy} onClick={() => setDialog('assign')}><UserPlus size={15} />{isAdmin ? 'Assign' : 'Take ownership'}</button>
                    {detail.workflow !== 'escalated' && <button className="btn" disabled={busy} onClick={() => setDialog('escalate')}><ArrowUpCircle size={15} />Escalate</button>}
                    <button className="btn" disabled={busy} onClick={() => setDialog('resolve')}><CheckCircle2 size={15} />Resolve</button>
                  </>}
                  {detail.workflow === 'resolved' && <button className="btn" disabled={busy} onClick={() => setDialog('reopen')}><RotateCcw size={15} />Reopen</button>}
                </div>
                <div className="mt-3 flex flex-wrap gap-2 border-t border-line pt-3 text-xs">
                  <span className="text-ink-3">Next:</span>
                  <Link className="text-hi hover:underline" to="/heatdiagnose" onClick={() => setSelectedId(detail.building_id)}>Why is {detail.building_id} hot?</Link>
                  <Link className="text-hi hover:underline" to={`/heatfix?building=${detail.building_id}`}>Test fixes</Link>
                  <Link className="text-hi hover:underline" to={`/heataction?new=1&building=${detail.building_id}&alert=${detail.id}`}>Create work order</Link>
                </div>
                <p className="mt-2 text-[11px] text-ink-3">Recorded as {user?.name}, with the plant-clock time and your reason. Escalation is an in-app notification only.</p>
              </Panel>
              <Panel title="Timeline" bodyClass="p-4">
                <ol className="relative max-h-[420px] space-y-3 overflow-auto border-l border-line-2 pl-4">
                  {detail.events.map((e) => (
                    <li key={e.id} className="relative">
                      <span className="absolute top-1.5 -left-[21px] h-2.5 w-2.5 rounded-full" style={{ background: e.type === 'resolved' || e.type === 'acknowledged' ? '#3DBE7A' : e.type === 'escalated' ? '#FF8A3D' : e.type === 'condition_cleared' ? '#70757E' : '#E53935' }} />
                      <div className="flex items-baseline justify-between gap-2 text-sm"><span className="font-medium">{EVENT_LABEL[e.type] ?? e.type}</span><span className="num text-xs text-ink-3">{fmtDayTime(e.ts)}</span></div>
                      <div className="text-xs text-ink-2">{e.detail}</div>
                      {(e.user_email || e.reason) && <div className="text-[11px] text-ink-3">{e.user_email}{e.user_email && e.reason ? ' · ' : ''}{e.reason && <>“{e.reason}”</>}</div>}
                    </li>
                  ))}
                </ol>
              </Panel>
            </div>
            <Comments alert={detail} onDone={setDetail} />
          </div>
        )}
      </div>
      {dialog && detail && <ActionDialog action={dialog} alert={detail} onClose={() => setDialog(null)}
        onSubmit={(reason, assignee) => { setDialog(null); void run(() => api.transition(detail.id, dialog, reason, assignee), `Alert #${detail.id}: ${dialog} recorded.`) }} />}
    </div>
  )
}

function Comments({ alert, onDone }: { alert: AlertFull; onDone: (a: AlertFull) => void }) {
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const toast = useToast()
  async function submit(e: FormEvent) {
    e.preventDefault()
    if (!text.trim()) return
    setBusy(true)
    try { onDone(await api.comment(alert.id, text.trim())); setText('') } catch (er) { toast('error', (er as Error).message) }
    setBusy(false)
  }
  return (
    <Panel title={`Comments (${alert.comments.length})`} icon={<MessageSquare size={16} />}>
      <ul className="space-y-2.5">
        {alert.comments.map((c) => (
          <li key={c.id} className="rounded-lg bg-white/[0.03] px-3 py-2">
            <div className="flex justify-between gap-2 text-xs text-ink-3"><span className="text-ink-2">{c.user_name}</span><span className="num">{c.sim_ts ? fmtDayTime(c.sim_ts) : ''}</span></div>
            <p className="mt-0.5 text-sm whitespace-pre-wrap">{c.body}</p>
          </li>
        ))}
        {alert.comments.length === 0 && <li className="text-sm text-ink-3">No comments yet. Note what was done on the floor.</li>}
      </ul>
      <form onSubmit={submit} className="mt-3 flex gap-2">
        <input id="alert-comment" className="field flex-1" maxLength={2000} placeholder="Add a comment" value={text} onChange={(e) => setText(e.target.value)} />
        <button className="btn btn-primary" disabled={busy || !text.trim()}>Post</button>
      </form>
    </Panel>
  )
}

function ActionDialog({ action, alert, onClose, onSubmit }: {
  action: Action; alert: AlertFull; onClose: () => void; onSubmit: (reason: string | undefined, assignee?: number) => void
}) {
  const { user, isAdmin } = useAuth()
  const [reason, setReason] = useState('')
  const [people, setPeople] = useState<{ id: number; name: string; role: string }[]>([])
  const [assignee, setAssignee] = useState<number | ''>(isAdmin ? '' : user?.id ?? '')
  useEffect(() => { if (action === 'assign' && isAdmin) api.assignees(alert.building_id).then(setPeople).catch(() => setPeople([])) }, [action, alert.building_id, isAdmin])
  const needsReason = action !== 'assign'
  const title = { assign: isAdmin ? 'Assign alert' : 'Take ownership', escalate: 'Escalate alert', resolve: 'Resolve alert', reopen: 'Reopen alert' }[action]
  return (
    <Modal title={`${title} #${alert.id}`} onClose={onClose} width="max-w-md">
      <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); onSubmit(reason.trim() || undefined, assignee === '' ? undefined : Number(assignee)) }}>
        {action === 'assign' && (isAdmin ? (
          <label className="block text-sm"><span className="mb-1 block text-ink-2">Assign to</span>
            <select id="assignee" className="field w-full" required value={assignee} onChange={(e) => setAssignee(e.target.value ? Number(e.target.value) : '')}>
              <option value="">Choose a person</option>{people.map((p) => <option key={p.id} value={p.id}>{p.name} ({p.role === 'admin' ? 'Admin' : 'Facility Manager'})</option>)}</select>
            <span className="mt-1 block text-xs text-ink-3">Only Admins and the Facility Managers assigned to {alert.building_id} are listed.</span></label>
        ) : <p className="text-sm text-ink-2">The alert will be assigned to you ({user?.name}).</p>)}
        {action === 'resolve' && alert.condition_active && <p className="rounded-lg bg-lv-orange/10 px-3 py-2 text-xs text-lv-orange">The heat condition is still active. If severity rises again, the alert reopens automatically.</p>}
        <label className="block text-sm"><span className="mb-1 block text-ink-2">Reason{needsReason ? '' : ' (optional)'}</span>
          <textarea id="action-reason" className="field h-24 w-full py-2" required={needsReason} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)}
            placeholder={{ assign: 'For example: shift lead for Line 2', escalate: 'Why it needs the safety officer', resolve: 'What was done', reopen: 'Why it needs attention again' }[action]} /></label>
        <div className="flex justify-end gap-2"><button type="button" className="btn" onClick={onClose}>Cancel</button><button className="btn btn-primary">Confirm</button></div>
      </form>
    </Modal>
  )
}
