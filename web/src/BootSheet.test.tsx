// @vitest-environment happy-dom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { BootSheet } from './BootSheet'

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

let host: HTMLDivElement
let root: Root

beforeEach(() => { host = document.createElement('div'); document.body.append(host); root = createRoot(host) })
afterEach(() => { act(() => root.unmount()); host.remove() })

it('renders status loading sheet while initializing', () => {
  act(() => { root.render(<BootSheet failed={false} onReload={vi.fn()} />) })
  const status = host.querySelector('[role="status"]')!
  expect(status.textContent).toContain('Loading circuit bench...')
  expect(host.querySelector('[role="alert"]')).toBeNull()
})

it('renders alert panel and Reload bench button when boot fails', () => {
  const onReload = vi.fn()
  act(() => { root.render(<BootSheet failed onReload={onReload} />) })
  const alert = host.querySelector('[role="alert"]')!
  expect(alert.textContent).toContain('The circuit bench did not load.')
  const btn = [...host.querySelectorAll('button')].find((b) => b.textContent === 'Reload bench')!
  act(() => { btn.click() })
  expect(onReload).toHaveBeenCalledTimes(1)
})
