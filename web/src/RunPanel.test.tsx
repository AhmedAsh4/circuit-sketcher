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
  return runReducer(view, { type: 'event', event: { event: 'approval', data: { proposal, issues: [] } } })
}

function type(input: HTMLInputElement, value: string) {
  act(() => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, value)
    input.dispatchEvent(new Event('input', { bubbles: true }))
  })
}

it('a second approval starts with fresh values, even for the same proposal', () => {
  const onDecision = vi.fn()
  const round1 = approval(runReducer(initialRun, { type: 'started' }))
  act(() => root.render(<RunPanel view={round1} onDecision={onDecision} />))
  type(host.querySelector<HTMLInputElement>('input[type="number"]')!, '330')

  const decided = runReducer(round1, { type: 'decided', decision: { type: 'edit', ops: [{ ...setR1, value: 330 }] } })
  const round2 = approval(decided)
  act(() => root.render(<RunPanel view={round2} onDecision={onDecision} />))

  expect(host.querySelector<HTMLInputElement>('input[type="number"]')!.value).toBe('100')
  const edit = [...host.querySelectorAll('button')].find((b) => b.textContent === 'Approve with my values')!
  expect(edit.disabled).toBe(true)
})
