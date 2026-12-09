// @vitest-environment happy-dom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { COOKIE_NOTICE_KEY, CookieNotice } from './CookieNotice'

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

let host: HTMLDivElement
let root: Root

beforeEach(() => {
  localStorage.clear()
  host = document.createElement('div')
  document.body.append(host)
  root = createRoot(host)
})

afterEach(() => {
  act(() => root.unmount())
  host.remove()
  vi.restoreAllMocks()
})

it('shows notice on first visit and hides permanently after clicking Got it', () => {
  act(() => { root.render(<CookieNotice />) })
  expect(host.textContent).toContain('Circuit Sketcher uses essential cookies only for sign-in. No analytics or tracking.')
  expect(host.querySelector('a[href="/cookies"]')?.textContent).toBe('Cookie policy')

  const gotIt = [...host.querySelectorAll('button')].find((b) => b.textContent === 'Got it')!
  act(() => { gotIt.click() })
  expect(localStorage.getItem(COOKIE_NOTICE_KEY)).toBe('1')
  expect(host.textContent).toBe('')

  // Stays hidden on remount.
  act(() => { root.unmount(); root = createRoot(host); root.render(<CookieNotice />) })
  expect(host.textContent).toBe('')
})

it('stays hidden when localStorage throws', () => {
  vi.stubGlobal('localStorage', {
    getItem: () => { throw new Error('blocked') },
    setItem: () => { throw new Error('blocked') },
  })
  act(() => { root.render(<CookieNotice />) })
  expect(host.textContent).toBe('')
  vi.unstubAllGlobals()
})
