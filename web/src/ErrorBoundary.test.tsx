// @vitest-environment happy-dom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { ErrorBoundary } from './ErrorBoundary'

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

let host: HTMLDivElement
let root: Root

beforeEach(() => { host = document.createElement('div'); document.body.append(host); root = createRoot(host) })
afterEach(() => { act(() => root.unmount()); host.remove(); vi.restoreAllMocks() })

function Bomb(): null {
  throw new Error('render crash')
}

it('catches child errors, logs to console.error, and shows recovery UI', () => {
  const errSpy = vi.spyOn(console, 'error').mockImplementation(() => {})
  act(() => {
    root.render(
      <ErrorBoundary>
        <Bomb />
      </ErrorBoundary>,
    )
  })
  expect(errSpy).toHaveBeenCalled()
  expect(host.querySelector('h1')?.textContent).toBe('Something went wrong')
  expect(host.textContent).toContain('The bench hit an error it could not recover from.')
  expect([...host.querySelectorAll('button')].find((b) => b.textContent === 'Reload bench')).toBeTruthy()
  expect(host.querySelector('a[href="/contact"]')?.textContent).toBe('Contact support')
})
