// @vitest-environment happy-dom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { Notices } from './Notices'

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

let host: HTMLDivElement
let root: Root

beforeEach(() => { host = document.createElement('div'); document.body.append(host); root = createRoot(host) })
afterEach(() => { act(() => root.unmount()); host.remove() })

it('renders success as status and error as alert, never using ul/li, and dismisses by id', () => {
  const onDismiss = vi.fn()
  act(() => {
    root.render(
      <Notices
        notices={[
          { id: 1, kind: 'success', text: 'Signed in as alice.' },
          { id: 2, kind: 'error', text: 'Sign-in failed. Try again.' },
        ]}
        onDismiss={onDismiss}
      />,
    )
  })
  expect(host.querySelector('ul, ol, li')).toBeNull()
  const status = host.querySelector('[role="status"]')!
  expect(status.getAttribute('aria-live')).toBe('polite')
  expect(status.textContent).toContain('Signed in as alice.')

  const alert = host.querySelector('[role="alert"]')!
  expect(alert.textContent).toContain('Sign-in failed. Try again.')

  const dismissButtons = host.querySelectorAll<HTMLButtonElement>('button[aria-label="Dismiss notice"]')
  expect(dismissButtons).toHaveLength(2)
  act(() => { dismissButtons[1].click() })
  expect(onDismiss).toHaveBeenCalledWith(2)
})
