// @vitest-environment happy-dom
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { fetchAuth, PENDING_KEY, savePending, SIGNED_OUT, signIn, signOut, takePending } from './auth'
import { NETWORK } from './errors'

beforeEach(() => { sessionStorage.clear() })
afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks() })

it('takePending returns the saved circuit once and null afterwards or for garbage', () => {
  savePending({ example: 2, xml: '<cir/>', edited: true })
  expect(takePending()).toEqual({ example: 2, xml: '<cir/>', edited: true })
  expect(takePending()).toBeNull()

  sessionStorage.setItem(PENDING_KEY, '{bad json')
  expect(takePending()).toBeNull()
  expect(sessionStorage.getItem(PENDING_KEY)).toBeNull()

  sessionStorage.setItem(PENDING_KEY, JSON.stringify({ example: 'two', xml: 5 }))
  expect(takePending()).toBeNull()
})

it('fetchAuth maps config and session payloads and degrades to SIGNED_OUT on failure', async () => {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    if (url === '/api/config') return new Response(JSON.stringify({ live_runs: true, providers: ['github', 'google'] }), { status: 200 })
    if (url === '/api/auth/me') {
      return new Response(JSON.stringify({
        user: { id: 'u1', provider: 'github', display_name: 'alice' },
        csrf_token: 'tok-1',
        quota: { used: 2, limit: 10, remaining: 8, resets_at: '2026-12-10T00:00:00Z', global_exhausted: false },
      }), { status: 200 })
    }
    throw new Error(`unexpected ${url}`)
  }))
  expect(await fetchAuth()).toEqual({
    liveRuns: true,
    providers: ['github', 'google'],
    user: { id: 'u1', provider: 'github', display_name: 'alice' },
    csrf: 'tok-1',
    quota: { used: 2, limit: 10, remaining: 8, resets_at: '2026-12-10T00:00:00Z', global_exhausted: false },
  })

  vi.stubGlobal('fetch', vi.fn(async () => new Response('bad gateway', { status: 502 })))
  expect(await fetchAuth()).toEqual(SIGNED_OUT)
})

it('signIn saves pending circuit and navigates to provider login', () => {
  const assign = vi.fn()
  vi.stubGlobal('location', { ...window.location, assign })
  signIn('github', { example: 1, xml: '<cir><r/></cir>', edited: true })
  expect(takePending()).toEqual({ example: 1, xml: '<cir><r/></cir>', edited: true })
  expect(assign).toHaveBeenCalledWith('/api/auth/login/github')
})

it('signOut sends X-CSRF-Token and maps network errors to NETWORK', async () => {
  const fetchMock = vi.fn(async () => new Response('{"ok":true}', { status: 200 }))
  vi.stubGlobal('fetch', fetchMock)
  await signOut('csrf-abc')
  const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
  expect(url).toBe('/api/auth/logout')
  expect(init.method).toBe('POST')
  expect((init.headers as Record<string, string>)['X-CSRF-Token']).toBe('csrf-abc')

  vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('Failed to fetch') }))
  await expect(signOut('csrf-abc')).rejects.toThrow(NETWORK)
})
