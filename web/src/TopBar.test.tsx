// @vitest-environment happy-dom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { SIGNED_OUT, type Auth } from './auth'
import { GALLERY } from './gallery'
import { TopBar } from './TopBar'

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

let host: HTMLDivElement
let root: Root

beforeEach(() => { host = document.createElement('div'); document.body.append(host); root = createRoot(host) })
afterEach(() => { act(() => root.unmount()); host.remove() })

function renderBar(auth: Auth, overrides: Partial<Parameters<typeof TopBar>[0]> = {}) {
  const onExample = vi.fn()
  const onSignIn = vi.fn()
  const onSignOut = vi.fn()
  act(() => {
    root.render(
      <TopBar
        examples={GALLERY}
        example={0}
        locked={false}
        auth={auth}
        onExample={onExample}
        onSignIn={onSignIn}
        onSignOut={onSignOut}
        {...overrides}
      />,
    )
  })
  return { onExample, onSignIn, onSignOut }
}

it('shows Replays of real runs and About link when live runs are off', () => {
  renderBar(SIGNED_OUT)
  expect(host.textContent).toContain('Replays of real runs')
  expect(host.querySelector('a[href="/about"]')?.textContent).toBe('About')
  expect(host.querySelector('button[aria-label^="Sign in"]')).toBeNull()
})

it('shows provider sign-in buttons when live runs are on and user is signed out', () => {
  const { onSignIn } = renderBar({ ...SIGNED_OUT, liveRuns: true, providers: ['github', 'google'] })
  expect(host.textContent).toContain('Replays')
  expect(host.textContent).toContain('Sign in:')
  const gh = host.querySelector<HTMLButtonElement>('button[aria-label="Sign in with GitHub"]')!
  const gg = host.querySelector<HTMLButtonElement>('button[aria-label="Sign in with Google"]')!
  expect(gh.textContent).toBe('GitHub')
  expect(gg.textContent).toBe('Google')
  act(() => { gh.click() })
  expect(onSignIn).toHaveBeenCalledWith('github')
})

it('shows remaining quota, display name, and Sign out when signed in', () => {
  const { onSignOut } = renderBar({
    liveRuns: true,
    providers: ['github'],
    user: { id: 'u1', provider: 'github', display_name: 'alice' },
    csrf: 'tok',
    quota: { used: 2, limit: 10, remaining: 8, resets_at: '2026-12-10T00:00:00Z', global_exhausted: false },
  })
  expect(host.textContent).toContain('Live · 8 of 10 left')
  expect(host.textContent).toContain('alice')
  const out = [...host.querySelectorAll('button')].find((b) => b.textContent === 'Sign out')!
  act(() => { out.click() })
  expect(onSignOut).toHaveBeenCalledTimes(1)
})
