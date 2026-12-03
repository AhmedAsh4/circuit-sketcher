// @vitest-environment happy-dom
import { expect, it } from 'vitest'
import type { Issue } from './checkLoop'
import { addMarkers } from './markers'

const SVG = '<svg xmlns="http://www.w3.org/2000/svg"><g transform="translate(-9,-40)"><path d="M 96 224 L 96 177"/></g></svg>'
const ISSUE: Issue = { code: 'LED_NO_RESISTOR', severity: 'error', components: ['D1'], nodes: [], message: 'D1 has no resistor', coords: [[224, 160]] }

it('puts circles inside the first g', () => {
  const g = new DOMParser().parseFromString(addMarkers(SVG, [ISSUE]), 'image/svg+xml').querySelector('g')!
  expect(g.querySelectorAll('circle')).toHaveLength(1)
  expect(g.querySelector('circle')!.getAttribute('cx')).toBe('224')
  expect(g.querySelector('circle title')!.textContent).toBe('D1 has no resistor')
})

it('returns non-svg input unchanged', () => {
  expect(addMarkers('not svg', [ISSUE])).toBe('not svg')
})
