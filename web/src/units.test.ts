import { expect, it } from 'vitest'
import { formatSI } from './units'

it('writes three significant figures with an SI prefix and the unit', () => {
  expect(formatSI(0.0964, 'A')).toBe('96.4 mA')
  expect(formatSI(470, 'ohm')).toBe('470 Ω')
  expect(formatSI(4700, 'ohm')).toBe('4.70 kΩ')
  expect(formatSI(0.000012, 'A')).toBe('12.0 µA')
})

it('rolls a rounded value over to the next prefix', () => {
  expect(formatSI(0.00099996, 'A')).toBe('1.00 mA')
  expect(formatSI(999.96, 'ohm')).toBe('1.00 kΩ')
})

it('handles zero, negatives and the ends of the prefix range', () => {
  expect(formatSI(0, 'V')).toBe('0.00 V')
  expect(formatSI(-2.5, 'V')).toBe('-2.50 V')
  expect(formatSI(2.2e6, 'ohm')).toBe('2.20 MΩ')
  expect(formatSI(4.7e-12, 'W')).toBe('4.70 pW')
})

it('carries 0.9996 A up to 1.00 A', () => {
  expect(formatSI(0.9996, 'A')).toBe('1.00 A')
})

it('stops at M and p and never writes an exponent', () => {
  expect(formatSI(1e9, 'ohm')).toBe('1000 MΩ')
  expect(formatSI(999.96e6, 'ohm')).toBe('1000 MΩ')
  expect(formatSI(1.234e10, 'ohm')).toBe('12340 MΩ')
  expect(formatSI(1e-15, 'A')).toBe('0.00100 pA')
  expect(formatSI(1e-20, 'A')).toBe('0.00 pA')
})
