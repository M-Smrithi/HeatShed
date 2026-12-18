import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { api } from './api'
import type { Alert, AlertEvent, AlertSummary, Building, SimState } from './types'

export type ActiveScenario = Awaited<ReturnType<typeof api.scenarioActive>>['active']

interface SimCtx {
  sim: SimState | null
  buildings: Building[]
  openAlerts: Alert[]
  summary: AlertSummary | null
  scenario: ActiveScenario
  unread: number
  version: number              // bumps whenever the clock moves, so pages can refetch
  playing: boolean
  busy: boolean
  error: string | null
  lastEvents: AlertEvent[]
  selectedId: string
  setSelectedId: (id: string) => void
  advance: (hours: number) => Promise<void>
  reset: () => Promise<void>
  togglePlay: () => void
  refresh: () => Promise<void>
}

const Ctx = createContext<SimCtx | null>(null)

export function SimProvider({ children }: { children: ReactNode }) {
  const [sim, setSim] = useState<SimState | null>(null)
  const [buildings, setBuildings] = useState<Building[]>([])
  const [openAlerts, setOpenAlerts] = useState<Alert[]>([])
  const [summary, setSummary] = useState<AlertSummary | null>(null)
  const [scenario, setScenario] = useState<ActiveScenario>(null)
  const [unread, setUnread] = useState(0)
  const [version, setVersion] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [lastEvents, setLastEvents] = useState<AlertEvent[]>([])
  const [selectedId, setSelectedId] = useState('B-12')
  const busyRef = useRef(false)

  const refresh = useCallback(async () => {
    try {
      const [s, b, a, sm, sc, n] = await Promise.all([api.simState(), api.buildings(), api.alerts('open'), api.alertSummary(),
        api.scenarioActive(), api.notifications()])
      setSim(s); setBuildings(b); setOpenAlerts(a); setSummary(sm); setScenario(sc.active); setUnread(n.unread); setError(null)
      setSelectedId((cur) => (b.length && !b.some((x) => x.id === cur) ? (b.find((x) => x.id === 'B-12') ?? b[0]).id : cur))
      setVersion((v) => v + 1)
    } catch (e) {
      setError((e as Error).message); setPlaying(false)
    }
  }, [])

  const advance = useCallback(async (hours: number) => {
    if (busyRef.current) return
    busyRef.current = true; setBusy(true)
    try {
      const r = await api.advance(hours)
      setLastEvents(r.new_events)
      if (r.from_ts === r.to_ts) setPlaying(false) // reached the end of the record
      await refresh()
    } catch (e) {
      setError((e as Error).message); setPlaying(false)
    } finally {
      busyRef.current = false; setBusy(false)
    }
  }, [refresh])

  const reset = useCallback(async () => {
    setPlaying(false); setBusy(true)
    try { await api.reset(); setLastEvents([]); await refresh() } catch (e) { setError((e as Error).message) }
    setBusy(false)
  }, [refresh])

  useEffect(() => { void refresh() }, [refresh])

  useEffect(() => {
    if (!playing) return
    const t = setInterval(() => { void advance(1) }, 1400)
    return () => clearInterval(t)
  }, [playing, advance])

  return (
    <Ctx.Provider value={{ sim, buildings, openAlerts, summary, scenario, unread, version, playing, busy, error, lastEvents, selectedId,
      setSelectedId, advance, reset, togglePlay: () => setPlaying((p) => !p), refresh }}>
      {children}
    </Ctx.Provider>
  )
}

export function useSim() {
  const c = useContext(Ctx)
  if (!c) throw new Error('useSim must be used inside SimProvider')
  return c
}
