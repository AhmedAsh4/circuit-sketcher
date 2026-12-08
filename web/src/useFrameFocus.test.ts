// @vitest-environment happy-dom
import { act, createElement, type RefObject } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, expect, it } from 'vitest'
import { useFrameFocus } from './useFrameFocus'

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

let host: HTMLDivElement
let root: Root

function Harness({ frame }: { frame: RefObject<HTMLIFrameElement | null> }) {
  useFrameFocus(frame)
  return createElement('button', { type: 'button', id: 'other' }, 'Other')
}

beforeEach(() => { host = document.createElement('div'); document.body.append(host); root = createRoot(host) })
afterEach(() => { act(() => root.unmount()); host.remove() })

it('marks the frame when Tab blurs into it, but not after focusin inside the page', () => {
  const frame = document.createElement('div') as unknown as HTMLIFrameElement
  const ref: RefObject<HTMLIFrameElement | null> = { current: frame }
  act(() => root.render(createElement(Harness, { frame: ref })))
  const other = host.querySelector('button')!

  // Pressing Tab and moving focus inside the parent page clears viaTab, so a click into the iframe does not mark it.
  window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Tab', bubbles: true }))
  other.dispatchEvent(new FocusEvent('focusin', { bubbles: true }))
  Object.defineProperty(document, 'activeElement', { configurable: true, get: () => frame })
  window.dispatchEvent(new Event('blur'))
  expect(frame.hasAttribute('data-keyboard-focus')).toBe(false)

  // Pressing Tab right before blurring into the frame marks it; returning focus clears it.
  window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Tab', bubbles: true }))
  window.dispatchEvent(new Event('blur'))
  expect(frame.hasAttribute('data-keyboard-focus')).toBe(true)
  window.dispatchEvent(new Event('focus'))
  expect(frame.hasAttribute('data-keyboard-focus')).toBe(false)
})
