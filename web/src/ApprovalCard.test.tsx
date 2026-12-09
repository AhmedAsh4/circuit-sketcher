// @vitest-environment happy-dom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { ApprovalCard } from './ApprovalCard'
import type { EditOp, Proposal } from './opText'

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

const addResistor: EditOp = { op: 'add_component', component: { id: 'R2', kind: 'resistor', pins: { a: 'vcc', b: 'n1' }, params: { r: 470 } } }
const proposal: Proposal = { ops: [addResistor], reason: 'The LED needs a resistor.' }

let host: HTMLDivElement
let root: Root

beforeEach(() => { host = document.createElement('div'); document.body.append(host); root = createRoot(host) })
afterEach(() => { act(() => root.unmount()); host.remove() })

function show(props: Partial<Parameters<typeof ApprovalCard>[0]> = {}) {
  const onDecision = vi.fn()
  act(() => root.render(<ApprovalCard proposal={proposal} onDecision={onDecision} {...props} />))
  return onDecision
}

function button(name: string): HTMLButtonElement {
  const found = [...host.querySelectorAll('button')].find((b) => b.textContent === name)
  if (!found) throw new Error(`no button ${name}`)
  return found
}

function type(input: HTMLInputElement, value: string) {
  act(() => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, value)
    input.dispatchEvent(new Event('input', { bubbles: true }))
  })
}

function cells(row: number): string[] {
  return [...host.querySelectorAll('tbody tr')[row].querySelectorAll('th, td')].map((c) => c.textContent ?? '')
}

it('lists the op as a register row: change, part, detail, value', () => {
  show()
  expect([...host.querySelectorAll('thead th')].map((h) => h.textContent)).toEqual(['Change', 'Part', 'Detail', 'Value'])
  expect(cells(0).slice(0, 3)).toEqual(['Add', 'R2', 'resistor between vcc and n1'])
  expect(cells(0)[3]).toContain('ohm')
  expect(host.textContent).toContain('The LED needs a resistor.')
})

it('names its region and headings', () => {
  show()
  expect(host.querySelector('section[aria-label="Proposed fix"] h3')!.textContent).toBe('Proposed fix')
})

it('shows why the proposal could not be drawn on the canvas', () => {
  show({ previewNote: 'R9 does not exist.' })
  expect(host.textContent).toContain('R9 does not exist.')
  expect(button('Approve')).toBeTruthy()
})

it('Approve sends an approve decision', () => {
  const onDecision = show()
  act(() => button('Approve').click())
  expect(onDecision).toHaveBeenCalledWith({ type: 'approve' })
})

it('Reject sends a reject decision', () => {
  const onDecision = show()
  act(() => button('Reject').click())
  expect(onDecision).toHaveBeenCalledWith({ type: 'reject' })
})

it('Approve with my values sends the edited ops and leaves the proposal alone', () => {
  const onDecision = show()
  const input = host.querySelector<HTMLInputElement>('input[type="number"]')!
  expect(input.getAttribute('aria-label') ?? host.querySelector('label')?.textContent).toContain('R2')
  expect(input.value).toBe('470')
  type(input, '1000')
  act(() => button('Approve with my values').click())
  expect(onDecision).toHaveBeenCalledTimes(1)
  const decision = onDecision.mock.calls[0][0]
  expect(decision.type).toBe('edit')
  expect(decision.ops).toEqual([{ ...addResistor, component: { ...addResistor.component, params: { r: 1000 } } }])
  expect(addResistor.component.params.r).toBe(470)
})

it('edits a set_param value', () => {
  const onDecision = show({ proposal: { ops: [{ op: 'set_param', component: 'R1', param: 'r', value: 100 }], reason: '' } })
  type(host.querySelector<HTMLInputElement>('input[type="number"]')!, '330')
  act(() => button('Approve with my values').click())
  expect(onDecision).toHaveBeenCalledWith({ type: 'edit', ops: [{ op: 'set_param', component: 'R1', param: 'r', value: 330 }] })
})

it('disables Approve with my values until a value changes or when it is invalid', () => {
  show()
  expect(button('Approve with my values').disabled).toBe(true)
  const input = host.querySelector<HTMLInputElement>('input[type="number"]')!
  type(input, '1000')
  expect(button('Approve with my values').disabled).toBe(false)
  expect(input.getAttribute('aria-invalid')).toBeNull()

  type(input, '0')
  expect(button('Approve with my values').disabled).toBe(true)
  expect(input.getAttribute('aria-invalid')).toBe('true')
  const posId = input.getAttribute('aria-describedby')!
  expect(document.getElementById(posId)?.textContent).toBe('Enter a positive number.')

  type(input, '')
  expect(button('Approve with my values').disabled).toBe(true)
  expect(input.getAttribute('aria-invalid')).toBe('true')
  const numId = input.getAttribute('aria-describedby')!
  expect(document.getElementById(numId)?.textContent).toBe('Enter a valid number.')
})

it('has no number field for ops without a numeric value', () => {
  show({ proposal: { ops: [{ op: 'remove_component', component: 'R1' }], reason: '' } })
  expect(host.querySelector('input')).toBeNull()
})

it('is read-only with the recorded decision', () => {
  const onDecision = show({ readOnly: true, decision: { type: 'approve' } })
  expect(host.querySelector('button')).toBeNull()
  expect(host.querySelector('input')).toBeNull()
  expect(cells(0)).toEqual(['Add', 'R2', 'resistor between vcc and n1', '470 ohm'])
  expect(host.textContent).toContain('Decision: approved')
  expect(onDecision).not.toHaveBeenCalled()
})
