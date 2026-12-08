// @vitest-environment happy-dom
import { expect, it } from 'vitest'
import type { Issue } from './checkLoop'
import { TOKEN_HEX } from './circuitjs'
import { addMarkers } from './markers'

const SVG = '<svg xmlns="http://www.w3.org/2000/svg"><g transform="translate(-9,-40)"><path d="M 96 224 L 96 177"/></g></svg>'
const ISSUE: Issue = { code: 'LED_NO_RESISTOR', severity: 'error', components: ['D1'], nodes: [], message: 'D1 has no resistor', coords: [[224, 160]] }

it('puts circles inside the first g', () => {
  const g = new DOMParser().parseFromString(addMarkers(SVG, [ISSUE]), 'image/svg+xml').querySelector('g')!
  expect(g.querySelectorAll('circle')).toHaveLength(1)
  expect(g.querySelector('circle')!.getAttribute('cx')).toBe('224')
  expect(g.querySelector('circle title')!.textContent).toBe('D1 has no resistor')
})

it('marks flags by class, coloured in pencil by the SVG\'s own stylesheet', () => {
  const doc = new DOMParser().parseFromString(addMarkers(SVG, [ISSUE]), 'image/svg+xml')
  const circle = doc.querySelector('circle')!
  expect(circle.getAttribute('class')).toBe('flag')
  for (const attr of ['stroke', 'fill', 'style']) expect(circle.hasAttribute(attr)).toBe(false)
  // The snapshot is an <img>, so page CSS cannot reach it; the colour travels inside the SVG.
  const style = doc.querySelector('style')!.textContent!
  expect(style).toContain('.flag')
  expect(style).toContain(TOKEN_HEX.pencil)
})

it('returns non-svg input unchanged', () => {
  expect(addMarkers('not svg', [ISSUE])).toBe('not svg')
})
