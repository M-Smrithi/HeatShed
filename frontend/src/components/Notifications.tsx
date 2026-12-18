import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Bell, CheckCheck } from 'lucide-react'
import { api } from '../lib/api'
import { useSim } from '../lib/sim'
import type { Notification } from '../lib/types'
import { fmtDayTime } from '../lib/format'

const SEV: Record<string, string> = { critical: '#FF4D4D', high: '#FF8A3D', medium: '#F2C94C', low: '#A9ADB5' }

/** In-app notifications only: HeatShed sends no email, SMS or push messages. */
export function NotificationBell() {
  const { unread, version, refresh } = useSim()
  const [open, setOpen] = useState(false)
  const [items, setItems] = useState<Notification[]>([])
  const [note, setNote] = useState('')
  const ref = useRef<HTMLDivElement>(null)
  const nav = useNavigate()
  useEffect(() => {
    if (!open) return
    api.notifications().then((r) => { setItems(r.items); setNote(r.note) }).catch(() => setItems([]))
  }, [open, version])
  useEffect(() => {
    const close = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false) }
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [])
  async function go(n: Notification) {
    if (!n.read_at) await api.readNotification(n.id).catch(() => undefined)
    setOpen(false); await refresh()
    if (n.link) nav(n.link)
  }
  return (
    <div className="relative" ref={ref}>
      <button className="btn relative w-9 justify-center px-0" onClick={() => setOpen((o) => !o)} aria-label={`Notifications, ${unread} unread`} aria-expanded={open}>
        <Bell size={16} />
        {unread > 0 && <span className="num absolute -top-1.5 -right-1.5 min-w-[18px] rounded-full bg-lv-red px-1 text-center text-[10.5px] leading-[18px] font-semibold text-white">{unread > 99 ? '99+' : unread}</span>}
      </button>
      {open && (
        <div className="absolute right-0 mt-2 w-[min(92vw,380px)] rounded-xl border border-line-2 bg-sidebar shadow-2xl">
          <div className="flex items-center justify-between border-b border-line px-4 py-2.5">
            <span className="text-sm font-semibold">Notifications</span>
            <button className="flex items-center gap-1 text-xs text-hi hover:underline disabled:opacity-40" disabled={!unread}
              onClick={async () => { await api.readAllNotifications(); await refresh(); setItems((x) => x.map((n) => ({ ...n, read_at: n.read_at ?? 'now' }))) }}>
              <CheckCheck size={13} />Mark all read</button>
          </div>
          <ul className="max-h-[60vh] overflow-auto p-1.5">
            {items.length === 0 && <li className="px-3 py-6 text-center text-sm text-ink-3">Nothing yet. High and Critical alerts, assignments and escalations appear here.</li>}
            {items.map((n) => (
              <li key={n.id}>
                <button onClick={() => void go(n)} className={`flex w-full gap-2.5 rounded-lg px-3 py-2 text-left hover:bg-white/5 ${n.read_at ? 'opacity-60' : ''}`}>
                  <span className="mt-1.5 h-2 w-2 shrink-0 rounded-full" style={{ background: n.read_at ? 'transparent' : SEV[n.severity ?? 'low'] ?? '#A9ADB5', boxShadow: `inset 0 0 0 1px ${SEV[n.severity ?? 'low'] ?? '#A9ADB5'}` }} />
                  <span className="min-w-0 flex-1">
                    <span className="block text-sm font-medium">{n.title}</span>
                    {n.body && <span className="line-clamp-2 block text-xs text-ink-2">{n.body}</span>}
                    <span className="num block text-[11px] text-ink-3">{n.sim_ts ? `Plant clock ${fmtDayTime(n.sim_ts)}` : ''}</span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
          <p className="border-t border-line px-4 py-2 text-[11px] text-ink-3">{note || 'In-app only. No email, SMS or push notification is sent.'}</p>
        </div>
      )}
    </div>
  )
}
