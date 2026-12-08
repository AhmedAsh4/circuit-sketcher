// @vitest-environment happy-dom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { RunPanel } from './RunPanel'
import type { EditOp, Proposal } from './opText'
import { initialRun, runReducer, type RunView } from './runState'

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

const setR1: EditOp = { op: 'set_param', component: 'R1', param: 'r', value: 100 }
const proposal: Proposal = { ops: [setR1], reason: 'R1 is too small.' }

let host: HTMLDivElement
let root: Root

beforeEach(() => { host = document.createElement('div'); document.body.append(host); root = createRoot(host) })
afterEach(() => { act(() => root.unmount()); host.remove() })

function approval(view: RunView): RunView {
  return runReducer(view, { type: 'event', event: { event: 'approval', data: { proposal, issues: [] } }, at: 0 })
}

function type(input: HTMLInputElement, value: string) {
  act(() => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, value)
    input.dispatchEvent(new Event('input', { bubbles: true }))
  })
}

it('a second approval starts with fresh values, even for the same proposal', () => {
  const onDecision = vi.fn()
  const round1 = approval(runReducer(initialRun, { type: 'started', at: 0 }))
  act(() => root.render(<RunPanel view={round1} onDecision={onDecision} />))
  type(host.querySelector<HTMLInputElement>('input[type="number"]')!, '330')

  const decided = runReducer(round1, { type: 'decided', decision: { type: 'edit', ops: [{ ...setR1, value: 330 }] } })
  const round2 = approval(decided)
  act(() => root.render(<RunPanel view={round2} onDecision={onDecision} />))

  expect(host.querySelector<HTMLInputElement>('input[type="number"]')!.value).toBe('100')
  const edit = [...host.querySelectorAll('button')].find((b) => b.textContent === 'Approve with my values')!
  expect(edit.disabled).toBe(true)
})

// Events arrive at 1000, 3400, 4400 ... ms after a run that starts at 0.
const TIMES = [1000, 3400, 4400, 5400]
function events(view: RunView, ...list: { event: string; data: unknown }[]): RunView {
  return list.reduce((v, event, i) => runReducer(v, { type: 'event', event, at: TIMES[i] }), view)
}

it('shows the run as timeline steps, not a log', () => {
  const view = events(runReducer(initialRun, { type: 'started', at: 0 }),
    { event: 'node', data: { name: 'ingest' } }, { event: 'node', data: { name: 'check' } })
  act(() => root.render(<RunPanel view={view} onDecision={vi.fn()} />))
  const region = host.querySelector('section[aria-label="Agent run"]')!
  const rows = [...region.querySelectorAll('li')].map((li) => li.textContent)
  // each step's time is its own: from the event before it to its own event
  expect(rows.slice(0, 4)).toEqual(['doneRead the drawing1.0 s', 'doneCheck2.4 s', 'workingPropose a fix', 'waitingYour approval'])
  expect(region.querySelector('.runlog')).toBeNull()
})

it('a replay is one muted line and shows no playback times', () => {
  const view = events(runReducer(initialRun, { type: 'started', at: 0 }),
    { event: 'replay', data: { label: 'Replay of a real run', recorded_at: '2026-12-08T10:00:00Z', model: 'gemini-3.5-flash-lite' } },
    { event: 'node', data: { name: 'ingest' } }, { event: 'node', data: { name: 'check' } })
  act(() => root.render(<RunPanel view={view} onDecision={vi.fn()} />))
  expect(host.querySelector('.replay-line')!.textContent).toBe('Replay of a real run, gemini-3.5-flash-lite, 2026-12-08')
  expect(host.querySelector('.step-elapsed')).toBeNull()
})

it('shows the error of a failed run', () => {
  const view = events(runReducer(initialRun, { type: 'started', at: 0 }),
    { event: 'node', data: { name: 'ingest' } }, { event: 'error', data: { detail: 'Try again.' } })
  act(() => root.render(<RunPanel view={view} onDecision={vi.fn()} />))
  expect(host.querySelector('[role="alert"]')!.textContent).toBe('Try again.')
  expect(host.textContent).not.toContain('waiting')
})

it('a run that ends with an outcome and no explanation shows the outcome', () => {
  const view = events(runReducer(initialRun, { type: 'started', at: 0 }),
    { event: 'node', data: { name: 'ingest' } }, { event: 'done', data: { outcome: 'x', edits: [] } })
  act(() => root.render(<RunPanel view={view} onDecision={vi.fn()} />))
  expect(host.querySelector('.explanation')!.textContent).toBe('x')
})

it('an explanation, when one streamed, is shown once instead of the outcome', () => {
  const view = events(runReducer(initialRun, { type: 'started', at: 0 }),
    { event: 'token', data: { text: 'x. R2 limits the current.' } }, { event: 'done', data: { outcome: 'x.', edits: [] } })
  act(() => root.render(<RunPanel view={view} onDecision={vi.fn()} />))
  expect([...host.querySelectorAll('.explanation')].map((p) => p.textContent)).toEqual(['x. R2 limits the current.'])
})
