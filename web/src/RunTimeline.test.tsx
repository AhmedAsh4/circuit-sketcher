// @vitest-environment happy-dom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, expect, it } from 'vitest'
import { RunTimeline } from './RunTimeline'
import { STEP_LABELS, type Step } from './runState'

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

let host: HTMLDivElement
let root: Root

beforeEach(() => { host = document.createElement('div'); document.body.append(host); root = createRoot(host) })
afterEach(() => { act(() => root.unmount()); host.remove() })

const step = (label: string, over: Partial<Step> = {}): Step =>
  ({ node: 'x', label, state: 'done', startedMs: 0, endedMs: 0, round: 1, ...over })

const rows = () => [...host.querySelectorAll('li')].map((li) => li.textContent)

it('renders the seven labels, waiting before the run reaches them', () => {
  act(() => root.render(<RunTimeline steps={[]} live />))
  const labels = [...host.querySelectorAll('.step-label')].map((e) => e.textContent)
  expect(labels).toEqual(['Read the drawing', 'Check', 'Propose a fix', 'Your approval', 'Apply', 'Simulate', 'Explain'])
  expect(labels).toEqual([...STEP_LABELS])
  expect([...host.querySelectorAll('.step-state')].every((e) => e.textContent === 'waiting')).toBe(true)
})

it('shows the state word and the elapsed seconds of a finished step', () => {
  const steps = [step('Read the drawing', { startedMs: 1000, endedMs: 4400 }), step('Check', { state: 'working', startedMs: 4400, endedMs: null })]
  act(() => root.render(<RunTimeline steps={steps} live />))
  const [first, second, third] = [...host.querySelectorAll('li')]
  expect(first.querySelector('.step-state')!.textContent).toBe('done')
  expect(first.querySelector('.step-elapsed')!.textContent).toBe('3.4 s')
  expect(second.querySelector('.step-state')!.textContent).toBe('working')
  expect(second.querySelector('.step-elapsed')).toBeNull()
  expect(third.querySelector('.step-state')!.textContent).toBe('waiting')
})

it('can hide elapsed seconds', () => {
  act(() => root.render(<RunTimeline steps={[step('Check', { startedMs: 0, endedMs: 3400 })]} live showElapsed={false} />))
  expect(host.querySelector('.step-elapsed')).toBeNull()
})

it('a second round gets its own heading and its own steps', () => {
  const steps = [
    step('Propose a fix'), step('Simulate', { state: 'done' }),
    step('Propose a fix', { round: 2, state: 'working', endedMs: null }),
  ]
  act(() => root.render(<RunTimeline steps={steps} live />))
  expect(host.textContent).toContain('Round 2')
  // The first round shows only what happened; the open round lists what is still to come.
  expect(rows()).toEqual([
    'donePropose a fix0.0 s', 'doneSimulate0.0 s',
    'workingPropose a fix', 'waitingYour approval', 'waitingApply', 'waitingSimulate', 'waitingExplain',
  ])
})

it('a finished run lists no waiting steps', () => {
  act(() => root.render(<RunTimeline steps={[step('Check', { state: 'failed', startedMs: 0, endedMs: 1000 })]} live={false} />))
  expect(rows()).toEqual(['failedCheck1.0 s'])
})
