import { expect, it } from 'vitest'
import { describeOp, describeParts, formatSi, opValueText, touchedParts, type EditOp } from './opText'

it('formats SI values', () => {
  expect(formatSi(470, 'ohm')).toBe('470 ohm')
  expect(formatSi(1000, 'ohm')).toBe('1 kohm')
  expect(formatSi(4700, 'ohm')).toBe('4.7 kohm')
  expect(formatSi(2.2e-6, 'F')).toBe('2.2 uF')
  expect(formatSi(0, 'ohm')).toBe('0 ohm')
})

it('describes each op in words', () => {
  const add: EditOp = { op: 'add_component', component: { id: 'R2', kind: 'resistor', pins: { a: 'vcc', b: 'n1' }, params: { r: 470 } } }
  expect(describeOp(add)).toBe('Add resistor R2 (470 ohm) between vcc and n1')
  expect(describeOp({ op: 'remove_component', component: 'R1' })).toBe('Remove R1')
  expect(describeOp({ op: 'set_param', component: 'R1', param: 'r', value: 1000 })).toBe('Set R1 resistance to 1 kohm')
  expect(describeOp({ op: 'reconnect_pin', component: 'D1', pin: 'k', node: '0' })).toBe('Move pin k of D1 to node 0')
})

it('splits an op into register cells and a value', () => {
  const add: EditOp = { op: 'add_component', component: { id: 'R2', kind: 'resistor', pins: { a: 'vcc', b: 'n1' }, params: { r: 470 } } }
  expect(describeParts(add)).toEqual({ change: 'Add', part: 'R2', detail: 'resistor between vcc and n1' })
  expect(opValueText(add)).toBe('470 ohm')
  const set: EditOp = { op: 'set_param', component: 'R1', param: 'r', value: 1000 }
  expect(describeParts(set)).toEqual({ change: 'Set', part: 'R1', detail: 'resistance' })
  expect(opValueText(set)).toBe('1 kohm')
  expect(describeParts({ op: 'reconnect_pin', component: 'D1', pin: 'k', node: '0' })).toEqual({ change: 'Move', part: 'D1', detail: 'pin k to node 0' })
  expect(opValueText({ op: 'remove_component', component: 'R1' })).toBeNull()
})

it('names the parts the ops touch once each', () => {
  const add: EditOp = { op: 'add_component', component: { id: 'R2', kind: 'resistor', pins: { a: 'vcc', b: 'n1' }, params: { r: 470 } } }
  expect(touchedParts([add, { op: 'set_param', component: 'R2', param: 'r', value: 1 }, { op: 'remove_component', component: 'R1' }])).toEqual(['R2', 'R1'])
})
