// @vitest-environment happy-dom
// @vitest-environment-options { "settings": { "handleDisabledFileLoadingAsSuccess": true } }
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import App from './App'
import { PENDING_KEY, savePending, takePending } from './auth'
import { waitForSim } from './circuitjs'
import { GALLERY } from './gallery'

const simState = vi.hoisted(() => ({
  xml: '<cir/>',
  imports: [] as string[],
  sim: null as unknown,
}))

vi.mock('./circuitjs', async (original) => {
  const real = await original<typeof import('./circuitjs')>()
  const sim = {
    exportCircuit: () => simState.xml,
    importCircuit: async (text: string) => {
      simState.imports.push(text)
      simState.xml = text
    },
    getCircuitAsSVG: () => {},
    setSimRunning: () => {},
  }
  simState.sim = sim
  return {
    ...real,
    circuitjsUrl: () => 'about:blank',
    waitForSim: vi.fn(async () => sim),
    skinCircuitJS: vi.fn(),
    snapshotSvg: vi.fn(async () => '<svg></svg>'),
  }
});

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

type AuthConfig = {
  liveRuns: boolean
  providers: ('github' | 'google')[]
  user: { id: string; provider: 'github' | 'google'; display_name: string } | null
  csrf: string | null
  quota: { used: number; limit: number; remaining: number; resets_at: string; global_exhausted: boolean } | null
}

let host: HTMLDivElement
let root: Root
let fetchCalls: string[]
let authCfg: AuthConfig
let threadsStatus = 200
let logoutCsrf: string | null = null

const checkPayload = {
  circuit: { components: [{ id: 'V1' }] },
  issues: [{ code: 'LED_NO_RESISTOR', severity: 'error', components: ['D1'], nodes: [], message: 'No resistor', coords: [] }],
  sim: { ok: false, error: null },
  measurements: [],
}

function sseStream(events: string[]): ReadableStream<Uint8Array> {
  const bytes = new TextEncoder().encode(events.join(''))
  return new ReadableStream({ start(c) { c.enqueue(bytes); c.close() } })
}

beforeEach(() => {
  if (!HTMLDialogElement.prototype.showModal) {
    HTMLDialogElement.prototype.showModal = function showModal() { this.setAttribute('open', '') }
  }
  if (!HTMLDialogElement.prototype.close) {
    HTMLDialogElement.prototype.close = function close() { this.removeAttribute('open') }
  }
  localStorage.clear()
  sessionStorage.clear()
  fetchCalls = []
  logoutCsrf = null
  threadsStatus = 200
  simState.xml = '<cir/>'
  simState.imports = []
  authCfg = { liveRuns: true, providers: ['github', 'google'], user: null, csrf: null, quota: null }

  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    fetchCalls.push(url)
    if (url === '/api/config') {
      return new Response(JSON.stringify({ live_runs: authCfg.liveRuns, providers: authCfg.providers }), { status: 200 })
    }
    if (url === '/api/auth/me') {
      return new Response(JSON.stringify({ user: authCfg.user, csrf_token: authCfg.csrf, quota: authCfg.quota }), { status: 200 })
    }
    if (url === '/api/check') {
      return new Response(JSON.stringify(checkPayload), { status: 200 })
    }
    if (url === '/api/replays/led_no_resistor') {
      return new Response(sseStream(['event: replay\ndata: {"label":"Replay","recorded_at":"2026-12-08","model":"m"}\n\n', 'event: done\ndata: {"outcome":"Fixed.","edits":[]}\n\n']), { status: 200 })
    }
    if (url === '/api/threads') {
      if (threadsStatus !== 200) return new Response(JSON.stringify({ detail: 'Session ended.' }), { status: threadsStatus })
      return new Response(JSON.stringify({ thread_id: 't1' }), { status: 200 })
    }
    if (url === '/api/threads/t1/runs') {
      return new Response(sseStream(['event: done\ndata: {"outcome":"Fixed.","edits":[]}\n\n']), { status: 200 })
    }
    if (url === '/api/preview') {
      return new Response(JSON.stringify({ circuitjs: '<cir preview="1"/>' }), { status: 200 })
    }
    if (url === '/api/auth/logout') {
      logoutCsrf = (init?.headers as Record<string, string> | undefined)?.['X-CSRF-Token'] ?? null
      return new Response(JSON.stringify({ ok: true }), { status: 200 })
    }
    throw new Error(`unexpected fetch ${url}`)
  }))

  host = document.createElement('div')
  document.body.append(host)
  root = createRoot(host)
})

afterEach(() => {
  act(() => root.unmount())
  host.remove()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  window.history.replaceState(null, '', '/')
})

const waitForEffects = async (ms = 60) => {
  await act(async () => { await new Promise((r) => setTimeout(r, ms)) })
}

async function waitForButton(text: string): Promise<HTMLButtonElement> {
  let found: HTMLButtonElement | undefined
  await vi.waitFor(async () => {
    await waitForEffects(40)
    found = [...host.querySelectorAll('button')].find((b) => b.textContent === text)
    if (!found) throw new Error(`no button ${text} yet; aside=${host.querySelector('aside')?.textContent}`)
  }, { timeout: 2000, interval: 20 })
  return found!
}

function button(text: string): HTMLButtonElement {
  const found = [...host.querySelectorAll('button')].find((b) => b.textContent === text)
  if (!found) throw new Error(`no button ${text}`)
  return found
}

it('signed-out Fix on unedited example plays replay; on edited circuit prompts sign-in and saves drawing on GitHub click', async () => {
  const assign = vi.fn()
  vi.stubGlobal('location', { ...window.location, assign })

  act(() => { root.render(<App />) })
  const fixBtn = await waitForButton('Fix it')

  act(() => { fixBtn.click() })
  await waitForEffects()
  expect(fetchCalls).toContain('/api/replays/led_no_resistor')
  const fixBtnAgain = await waitForButton('Fix it')

  // User edits the drawing.
  simState.xml = '<cir edited="1"/>'
  fetchCalls = []
  act(() => { fixBtnAgain.click() })
  await waitForEffects()
  expect(fetchCalls).not.toContain('/api/replays/led_no_resistor')
  expect(host.textContent).toContain('Live fixes send your circuit to Gemini or Groq.')

  const ghBtn = host.querySelector<HTMLButtonElement>('section[aria-label="Fix"] button[aria-label="Sign in with GitHub"]')!
  act(() => { ghBtn.click() })
  expect(assign).toHaveBeenCalledWith('/api/auth/login/github')
  expect(takePending()).toEqual({ example: 0, xml: '<cir edited="1"/>', edited: true })
})

it('restores cs_pending_circuit on mount, clears key, shows Signed in notice, and preserves edited state', async () => {
  savePending({ example: 1, xml: '<cir restored="yes"/>', edited: true })
  authCfg = {
    liveRuns: true,
    providers: ['github'],
    user: { id: 'u1', provider: 'github', display_name: 'alice' },
    csrf: 'csrf-1',
    quota: { used: 0, limit: 10, remaining: 10, resets_at: '2026-12-10T00:00:00Z', global_exhausted: false },
  }

  act(() => { root.render(<App />) })
  const fixBtn = await waitForButton('Fix it')

  expect(simState.imports).toContain('<cir restored="yes"/>')
  expect(sessionStorage.getItem(PENDING_KEY)).toBeNull()
  expect(host.textContent).toContain('Signed in as alice.')

  // Sign out locally and click Fix it: restored drawing must still be treated as edited (prompts sign-in, no replay).
  act(() => { button('Sign out').click() })
  await waitForEffects()
  fetchCalls = []
  act(() => { fixBtn.click() })
  await waitForEffects()
  expect(fetchCalls).not.toContain('/api/replays/led_ok')
  expect(host.textContent).toContain('Live fixes send your circuit to Gemini or Groq.')
  expect(GALLERY[1].xml).not.toBe('<cir restored="yes"/>')
})

it('shows auth_error alert and clears the query string', async () => {
  window.history.replaceState(null, '', '/?auth_error=failed')
  act(() => { root.render(<App />) })
  await waitForEffects(200)
  const alert = host.querySelector('[role="alert"]')!
  expect(alert.textContent).toContain('Sign-in failed. Try again.')
  expect(window.location.search).toBe('')
})

it('disables Fix it when quota is spent, offers Watch replay, handles 401 and Sign out', async () => {
  authCfg = {
    liveRuns: true,
    providers: ['github'],
    user: { id: 'u1', provider: 'github', display_name: 'alice' },
    csrf: 'csrf-tok',
    quota: { used: 10, limit: 10, remaining: 0, resets_at: '2026-12-10T00:00:00Z', global_exhausted: false },
  }

  act(() => { root.render(<App />) })
  expect((await waitForButton('Fix it')).disabled).toBe(true)
  expect(host.textContent).toContain('You have used all 10 live fixes for today. Quota resets at 00:00 UTC.')
  expect(button('Watch replay')).toBeTruthy()

  // Switch to Sign out test with fresh quota.
  act(() => { button('Sign out').click() })
  await waitForEffects()
  expect(logoutCsrf).toBe('csrf-tok')
  expect(host.textContent).toContain('Signed out.')

  // 401 on run start clears auth and notifies.
  authCfg = {
    liveRuns: true,
    providers: ['github'],
    user: { id: 'u1', provider: 'github', display_name: 'alice' },
    csrf: 'csrf-tok',
    quota: { used: 1, limit: 10, remaining: 9, resets_at: '2026-12-10T00:00:00Z', global_exhausted: false },
  }
  act(() => { root.unmount(); root = createRoot(host); root.render(<App />) })
  const fixBtn2 = await waitForButton('Fix it')
  threadsStatus = 401
  act(() => { fixBtn2.click() })
  await waitForEffects()
  expect(host.textContent).toContain('Your session ended. Sign in again to run live fixes.')
  expect(host.querySelector('header button[aria-label="Sign in with GitHub"]')).toBeTruthy()
})

it('confirms example switch only when edited, and confirms sign-out over a pending approval', async () => {
  authCfg = {
    liveRuns: true,
    providers: ['github'],
    user: { id: 'u1', provider: 'github', display_name: 'alice' },
    csrf: 'csrf-tok',
    quota: { used: 0, limit: 10, remaining: 10, resets_at: '2026-12-10T00:00:00Z', global_exhausted: false },
  }

  act(() => { root.render(<App />) })
  await waitForButton('Fix it')

  const select = host.querySelector<HTMLSelectElement>('select[aria-label="Start from an example"]')!
  // Unedited switch opens no dialog.
  act(() => {
    select.value = '1'
    select.dispatchEvent(new Event('change', { bubbles: true }))
  })
  await waitForEffects(100)
  expect(host.querySelector('dialog')?.open).toBeFalsy()
  expect(select.value).toBe('1')

  // Edited switch opens dialog; Cancel keeps drawing and snaps select back; Confirm switches.
  simState.xml = '<cir user-edit="1"/>'
  act(() => {
    select.value = '0'
    select.dispatchEvent(new Event('change', { bubbles: true }))
  })
  const dialog = host.querySelector('dialog')!
  expect(dialog.open).toBe(true)
  expect(dialog.textContent).toContain('Discard your edits?')
  expect(select.value).toBe('1')
  act(() => { button('Cancel').click() })
  expect(dialog.open).toBe(false)
  expect(select.value).toBe('1')
  expect(simState.xml).toBe('<cir user-edit="1"/>')

  act(() => {
    select.value = '0'
    select.dispatchEvent(new Event('change', { bubbles: true }))
  })
  act(() => { button('Discard and switch').click() })
  await waitForEffects(100)
  expect(dialog.open).toBe(false)
  expect(select.value).toBe('0')

  // Start a run that pauses for approval, then click Sign out -> asks confirmation.
  const fixBtn = await waitForButton('Fix it')
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    if (url === '/api/config') return new Response(JSON.stringify({ live_runs: true, providers: ['github'] }), { status: 200 })
    if (url === '/api/auth/me') return new Response(JSON.stringify({ user: authCfg.user, csrf_token: 'c', quota: authCfg.quota }), { status: 200 })
    if (url === '/api/check') return new Response(JSON.stringify(checkPayload), { status: 200 })
    if (url === '/api/threads') return new Response(JSON.stringify({ thread_id: 't1' }), { status: 200 })
    if (url === '/api/preview') return new Response(JSON.stringify({ circuitjs: '<cir preview="1"/>' }), { status: 200 })
    if (url === '/api/threads/t1/runs') {
      return new Response(sseStream([
        'event: approval\ndata: {"proposal":{"ops":[{"op":"remove_component","component":"D1"}],"reason":"r"},"issues":[]}\n\n',
      ]), { status: 200 })
    }
    if (url === '/api/auth/logout') {
      logoutCsrf = (init?.headers as Record<string, string> | undefined)?.['X-CSRF-Token'] ?? null
      return new Response(JSON.stringify({ ok: true }), { status: 200 })
    }
    throw new Error(`unexpected ${url}`)
  }))

  act(() => { fixBtn.click() })
  await waitForButton('Approve')

  logoutCsrf = null
  act(() => { button('Sign out').click() })
  expect(dialog.open).toBe(true)
  expect(dialog.textContent).toContain('Sign out now?')
  expect(dialog.textContent).toContain('The proposed fix waiting for your approval will be dropped.')
  expect(logoutCsrf).toBeNull()

  act(() => { [...dialog.querySelectorAll('button')].find((b) => b.textContent === 'Sign out')!.click() })
  await waitForEffects()
  expect(logoutCsrf).toBe('c')
  expect(host.textContent).toContain('Signed out.')
})

it('renders inspector footer legal links and boot sheet while sim loads', async () => {
  act(() => { root.render(<App />) })
  expect(host.querySelector('.boot-sheet')?.textContent).toContain('Loading circuit bench…')
  for (const href of ['/about', '/contact', '/privacy', '/terms', '/cookies']) {
    expect(host.querySelector(`footer a[href="${href}"]`)).toBeTruthy()
  }
  await waitForEffects(80)
})

it('suppresses issue loading skeletons when CircuitJS boot fails', async () => {
  vi.mocked(waitForSim).mockRejectedValueOnce(new Error('boot failed'))
  act(() => { root.render(<App />) })
  await waitForEffects(50)
  expect(host.querySelector('.boot-sheet.is-failed')).toBeTruthy()
  expect(host.querySelector('.issues[aria-busy="true"]')).toBeNull()
})

it('loads default gallery example instead of staying blank when cs_pending_circuit example index is out of range', async () => {
  savePending({ example: 999, xml: '<cir><v/></cir>', edited: true })
  act(() => { root.render(<App />) })
  await waitForEffects(80)
  expect(simState.imports).toContain(GALLERY[0].xml)
  expect(takePending()).toBeNull()
})
