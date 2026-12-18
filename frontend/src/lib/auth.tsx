import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { api, tokenStore } from './api'
import type { User } from './types'

interface AuthCtx {
  user: User | null
  ready: boolean
  notice: string | null          // e.g. "Your session has expired"
  isAdmin: boolean
  signIn: (email: string, password: string) => Promise<void>
  demoSignIn: (role: 'admin' | 'manager') => Promise<void>
  signOut: () => Promise<void>
  clearNotice: () => void
}

const Ctx = createContext<AuthCtx | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [ready, setReady] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)

  useEffect(() => {
    if (!tokenStore.get()) { setReady(true); return }
    api.me().then(setUser).catch(() => setUser(null)).finally(() => setReady(true))
  }, [])

  useEffect(() => {
    const onUnauthorized = (e: Event) => {
      setUser((u) => { if (u) setNotice((e as CustomEvent<string>).detail); return null })
    }
    window.addEventListener('heatshed:unauthorized', onUnauthorized)
    return () => window.removeEventListener('heatshed:unauthorized', onUnauthorized)
  }, [])

  const accept = (r: { token: string; user: User }) => { tokenStore.set(r.token); setNotice(null); setUser(r.user) }
  const signIn = useCallback(async (email: string, password: string) => accept(await api.login(email, password)), [])
  const demoSignIn = useCallback(async (role: 'admin' | 'manager') => accept(await api.demoLogin(role)), [])
  const signOut = useCallback(async () => {
    try { await api.logout() } catch { /* already signed out */ }
    tokenStore.clear(); setUser(null)
  }, [])

  return (
    <Ctx.Provider value={{ user, ready, notice, isAdmin: user?.role === 'admin', signIn, demoSignIn, signOut, clearNotice: () => setNotice(null) }}>
      {children}
    </Ctx.Provider>
  )
}

export function useAuth() {
  const c = useContext(Ctx)
  if (!c) throw new Error('useAuth must be used inside AuthProvider')
  return c
}

export const roleLabel = (r: string) => (r === 'admin' ? 'Admin' : 'Facility Manager')
