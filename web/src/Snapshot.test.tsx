// @vitest-environment happy-dom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, expect, it } from 'vitest'
import { Snapshot } from './Snapshot'

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

let host: HTMLDivElement
let root: Root
const SVG = '<svg/>'

beforeEach(() => { host = document.createElement('div'); document.body.append(host); root = createRoot(host) })
afterEach(() => { act(() => root.unmount()); host.remove() })

it('captions flagged drawings as Flagged parts and clean ones as Drawing', () => {
  act(() => root.render(<Snapshot markedSvg={SVG} flagged />))
  expect(host.querySelector('figcaption')!.textContent).toBe('Flagged parts')
  expect(host.querySelector('img')!.getAttribute('alt')).toBe('Circuit with problem markers')

  act(() => root.render(<Snapshot markedSvg={SVG} flagged={false} />))
  expect(host.querySelector('figcaption')!.textContent).toBe('Drawing')
  expect(host.querySelector('img')!.getAttribute('alt')).toBe('Circuit with problem markers')
})
