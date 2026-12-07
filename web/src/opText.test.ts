import { expect, it } from 'vitest'
import { describeOp, formatSi, type EditOp } from './opText'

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
