import type { Level, LevelName } from './types'

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const DAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']

/** Timestamps are "YYYY-MM-DDTHH:MM" in plant local time (simulated calendar). */
export function parseTs(ts: string) {
  const [d, t] = ts.split('T')
  const [y, m, day] = d.split('-').map(Number)
  const [hh, mm] = t.split(':').map(Number)
  return new Date(y, m - 1, day, hh, mm)
}
export const fmtTime = (ts: string) => ts.slice(11, 16)
export const fmtDayTime = (ts: string) => {
  const d = parseTs(ts)
  return `${d.getDate()} ${MONTHS[d.getMonth()]} ${fmtTime(ts)}`
}
export const fmtLong = (ts: string) => {
  const d = parseTs(ts)
  return `${DAYS[d.getDay()]} ${d.getDate()} ${MONTHS[d.getMonth()]} ${d.getFullYear()}`
}
/** Plant-calendar date "YYYY-MM-DD…" → "DD-MM-YYYY" (Indian convention). */
export const fmtDate = (s: string | null | undefined) => {
  if (!s) return '–'
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(s)
  return m ? `${m[3]}-${m[2]}-${m[1]}` : s
}
/** Plant-clock timestamp "YYYY-MM-DDTHH:MM…" → "DD-MM-YYYY HH:MM". */
export const fmtDateTime = (s: string | null | undefined) => {
  if (!s) return '–'
  const t = /[T ](\d{2}:\d{2})/.exec(s)
  return t ? `${fmtDate(s)} ${t[1]}` : fmtDate(s)
}
/** Real-world instant (ISO with zone) → "DD-MM-YYYY HH:MM IST". */
export const fmtWall = (iso: string | null | undefined) => {
  if (!iso) return '–'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  const p = Object.fromEntries(new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Kolkata', day: '2-digit', month: '2-digit', year: 'numeric',
    hour: '2-digit', minute: '2-digit', hour12: false }).formatToParts(d).map((x) => [x.type, x.value]))
  return `${p.day}-${p.month}-${p.year} ${p.hour}:${p.minute} IST`
}
/** Short day label for a "YYYY-MM-DD" date: "Tue 17 Mar". */
export const fmtDayLabel = (s: string) => {
  const d = parseTs(`${s.slice(0, 10)}T00:00`)
  return `${DAYS[d.getDay()]} ${d.getDate()} ${MONTHS[d.getMonth()]}`
}
export const c1 = (v: number | null | undefined) => (v == null ? '–' : v.toFixed(1))

export const LEVELS: { level: Level; name: LevelName; label: string; color: string }[] = [
  { level: 0, name: 'green', label: 'Normal', color: '#3DBE7A' },
  { level: 1, name: 'yellow', label: 'Caution', color: '#F2C94C' },
  { level: 2, name: 'orange', label: 'Elevated', color: '#FF8A3D' },
  { level: 3, name: 'red', label: 'Severe', color: '#FF4D4D' },
]
export const levelInfo = (l: number) => LEVELS[Math.max(0, Math.min(3, l))]

/** Heat colour ramp for continuous values (charcoal → crimson → scarlet → pale). */
export function heatColor(v: number, lo: number, hi: number) {
  const stops = ['#2a2e35', '#4a1c1f', '#8E1616', '#C62828', '#FF3B30', '#FF7A59']
  const t = Math.max(0, Math.min(1, (v - lo) / (hi - lo))) * (stops.length - 1)
  const i = Math.min(stops.length - 2, Math.floor(t))
  const f = t - i
  const a = stops[i].match(/\w\w/g)!.map((h) => parseInt(h, 16))
  const b = stops[i + 1].match(/\w\w/g)!.map((h) => parseInt(h, 16))
  return `rgb(${a.map((x, k) => Math.round(x + (b[k] - x) * f)).join(',')})`
}

/** Indian rupee formatting: ₹12,34,567 or compact ₹12.3 L / ₹1.2 Cr. */
export const inr = (v: number | null | undefined) => (v == null ? '–' : `${v < 0 ? '−' : ''}₹${Math.abs(Math.round(v)).toLocaleString('en-IN')}`)
export const inrShort = (v: number | null | undefined) => {
  if (v == null) return '–'
  const a = Math.abs(v), s = v < 0 ? '−' : ''
  if (a >= 1e7) return `${s}₹${(a / 1e7).toFixed(2)} Cr`
  if (a >= 1e5) return `${s}₹${(a / 1e5).toFixed(1)} L`
  return `${s}₹${Math.round(a).toLocaleString('en-IN')}`
}
