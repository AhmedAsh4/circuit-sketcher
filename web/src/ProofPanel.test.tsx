// @vitest-environment happy-dom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, expect, it } from 'vitest'
import type { CheckResponse, Issue, Measurement } from './checkLoop'
import { ProofPanel } from './ProofPanel'
import { stripScale } from './strip'

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

let host: HTMLDivElement
let root: Root

beforeEach(() => { host = document.createElement('div'); document.body.append(host); root = createRoot(host) })
afterEach(() => { act(() => root.unmount()); host.remove() })

const ledCurrent = (value: number): Measurement =>
  ({ component: 'D1', quantity: 'current', value, unit: 'A', limit: 0.02 })
const overcurrent: Issue = { code: 'led_overcurrent', severity: 'error', components: ['D1'], nodes: [], message: 'D1 too much current', coords: [] }

function check(measurements: Measurement[], issues: Issue[] = [], ok = true): CheckResponse {
  return { circuit: { components: [] }, issues, sim: { ok, error: ok ? null : 'down' }, measurements }
}

const render = (node: React.ReactNode) => act(() => root.render(node))
const text = () => host.textContent ?? ''

it('shows the before and after values against the limit', () => {
  render(<ProofPanel before={check([ledCurrent(0.0964)], [overcurrent])} after={check([ledCurrent(0.0178)])} touched={['R1']} />)
  expect(host.querySelector('h3')!.textContent).toBe('Checked by ngspice')
  expect(text()).toContain('96.4 mA')
  expect(text()).toContain('17.8 mA')
  expect(text()).toContain('limit 20.0 mA')
  expect(text()).toContain('1 error before, none after')
  expect(host.querySelector('.strip')).not.toBeNull()
  // 96.4 mA is past three limits (60.0 mA), so it sits at the end
  expect(host.querySelector('.strip-past.is-before')!.textContent).toBe('96.4 mA')
})

it('sets the limit label on the left of a tick near the strip end', () => {
  render(<ProofPanel before={null} after={check([ledCurrent(0.0178)])} touched={['D1']} />)
  expect(host.querySelector('.strip-limit')!.classList.contains('is-flipped')).toBe(true)
  render(<ProofPanel before={check([ledCurrent(2.5)], [overcurrent])} after={check([ledCurrent(0.0178)])} touched={['D1']} />)
  expect(host.querySelector('.strip-limit')!.classList.contains('is-flipped')).toBe(false)
})

it('ends the strip at three times the limit and puts a huge value past it', () => {
  const scale = stripScale(2.5, 0.0178, 0.02)
  expect(scale.end).toBeCloseTo(0.06, 10)
  expect(scale.beforePast).toBe(true)
  expect(scale.afterPast).toBe(false)
  expect(stripScale(null, 0.0178, 0.02).end).toBeCloseTo(0.023, 10)

  render(<ProofPanel before={check([ledCurrent(2.5)], [overcurrent])} after={check([ledCurrent(0.0178)])} touched={['D1']} />)
  expect(text()).toContain('2.50 A')
  // the huge value sits at the end behind the break, its own figure beside it, in pencil
  const past = host.querySelector('.strip .strip-past')!
  expect(past.classList.contains('is-before')).toBe(true)
  expect(past.querySelector('.break')).not.toBeNull()
  expect(past.textContent).toBe('2.50 A')
  expect(host.querySelectorAll('.strip-past')).toHaveLength(1)
})

it('separates before and after marks when both exceed three times the limit', () => {
  render(<ProofPanel before={check([ledCurrent(0.12)], [overcurrent])} after={check([ledCurrent(0.08)], [overcurrent])} touched={['D1']} />)
  const paired = host.querySelectorAll('.strip .strip-past.is-paired')
  expect(paired).toHaveLength(2)
  expect(paired[0].classList.contains('is-before')).toBe(true)
  expect(paired[1].classList.contains('is-after')).toBe(true)
})

it('a part with no value before the fix shows only its after value', () => {
  const resistor: Measurement = { component: 'R1', quantity: 'power', value: 0.12, unit: 'W', limit: 0.25 }
  render(<ProofPanel before={check([ledCurrent(0.0964)], [overcurrent])} after={check([ledCurrent(0.0178), resistor])} touched={['R1']} />)
  const row = [...host.querySelectorAll('.proof-row')].find((r) => r.textContent!.includes('R1'))!
  expect(row.textContent).toContain('120 mW')
  expect(row.textContent).toContain('new part')
  expect(row.querySelectorAll('.mark')).toHaveLength(1)
  expect(row.querySelector('.strip-past')).toBeNull()

  render(<ProofPanel before={check([], [], false)} after={check([ledCurrent(0.0178)])} touched={['D1']} />)
  expect(text()).toContain('17.8 mA')
  expect(text()).toContain('no value before the fix')
  expect(host.querySelectorAll('.mark')).toHaveLength(1)

  render(<ProofPanel before={null} after={check([ledCurrent(0.0178)])} touched={['D1']} />)
  expect(text()).toContain('no value before the fix')
})

it('lists values with no limit in a register, and leaves out parts the run did not touch', () => {
  const out: Measurement = { component: 'U1', quantity: 'voltage', value: -4.5, unit: 'V', limit: null }
  const other: Measurement = { component: 'D2', quantity: 'current', value: 0.01, unit: 'A', limit: 0.02 }
  render(<ProofPanel before={check([])} after={check([out, other])} touched={['U1']} />)
  expect(host.querySelector('table')!.textContent).toContain('-4.50 V')
  expect(text()).not.toContain('D2')
})

it('says the fix is not verified when the simulator did not run after it', () => {
  render(<ProofPanel before={check([ledCurrent(0.0964)], [overcurrent])} after={check([], [], false)} touched={['D1']} />)
  expect(text()).toContain('Not verified: the simulator is unavailable.')
  expect(host.querySelector('.strip')).toBeNull()
  expect(text()).not.toContain('Checked by ngspice')
})
