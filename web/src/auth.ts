// Client helpers for OAuth sign-in, session/quota state, and preserving the drawing across redirect.
import { httpMessage, messageFor } from './errors'
import { HttpError } from './runStream'

export type Provider = 'github' | 'google'

export type Quota = {
  used: number
  limit: number
  remaining: number
  resets_at: string
  global_exhausted: boolean
}

export type AuthUser = {
  id: string
  provider: Provider
  display_name: string
}

export type Auth = {
  liveRuns: boolean
  providers: Provider[]
  user: AuthUser | null
  csrf: string | null
  quota: Quota | null
}

export const SIGNED_OUT: Auth = {
  liveRuns: false,
  providers: [],
  user: null,
  csrf: null,
  quota: null,
}

export type PendingCircuit = {
  example: number
  xml: string
  edited: boolean
}

export const PENDING_KEY = 'cs_pending_circuit'

function isProvider(value: unknown): value is Provider {
  return value === 'github' || value === 'google'
}

export async function fetchAuth(): Promise<Auth> {
  try {
    const [cfgRes, meRes] = await Promise.all([fetch('/api/config'), fetch('/api/auth/me')])
    if (!cfgRes.ok || !meRes.ok) return SIGNED_OUT
    const [cfg, me] = await Promise.all([cfgRes.json(), meRes.json()])
    const liveRuns = cfg?.live_runs === true
    const providers = liveRuns && Array.isArray(cfg?.providers)
      ? cfg.providers.filter(isProvider)
      : []
    if (!liveRuns || !me?.user || !isProvider(me.user.provider)) {
      return { liveRuns, providers, user: null, csrf: null, quota: null }
    }
    return {
      liveRuns,
      providers,
      user: {
        id: String(me.user.id),
        provider: me.user.provider,
        display_name: String(me.user.display_name),
      },
      csrf: typeof me.csrf_token === 'string' ? me.csrf_token : null,
      quota: me.quota ?? null,
    }
  } catch {
    return SIGNED_OUT
  }
}

export function savePending(pending: PendingCircuit): void {
  try {
    sessionStorage.setItem(PENDING_KEY, JSON.stringify(pending))
  } catch {
    // Private browsing or storage quota errors do not block sign-in.
  }
}

export function peekPending(): PendingCircuit | null {
  let raw: string | null = null
  try {
    raw = sessionStorage.getItem(PENDING_KEY)
    if (raw === null) return null
  } catch {
    return null
  }
  try {
    const parsed: unknown = JSON.parse(raw)
    if (typeof parsed !== 'object' || parsed === null) return null
    const p = parsed as Record<string, unknown>
    if (typeof p.example !== 'number' || !Number.isInteger(p.example) || p.example < 0) return null
    if (typeof p.xml !== 'string' || typeof p.edited !== 'boolean') return null
    return { example: p.example, xml: p.xml, edited: p.edited }
  } catch {
    return null
  }
}

export function clearPending(): void {
  try {
    sessionStorage.removeItem(PENDING_KEY)
  } catch {
    // Ignore storage access errors.
  }
}

export function takePending(): PendingCircuit | null {
  const pending = peekPending()
  if (pending !== null || sessionStorageKeyPresent()) clearPending()
  return pending
}

function sessionStorageKeyPresent(): boolean {
  try {
    return sessionStorage.getItem(PENDING_KEY) !== null
  } catch {
    return false
  }
}

export function signIn(provider: Provider, pending: PendingCircuit): void {
  savePending(pending)
  window.location.assign(`/api/auth/login/${provider}`)
}

export async function signOut(csrf: string | null): Promise<void> {
  let res: Response
  try {
    res = await fetch('/api/auth/logout', {
      method: 'POST',
      headers: csrf ? { 'X-CSRF-Token': csrf } : undefined,
    })
  } catch (err) {
    throw new Error(messageFor(err))
  }
  if (!res.ok) {
    const detail = await res.json().then((b) => (typeof b?.detail === 'string' ? b.detail : null), () => null)
    throw new HttpError(httpMessage(res.status, detail, 'Could not sign out. Try again.'), res.status)
  }
}
