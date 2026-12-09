import { afterEach, expect, it, vi } from 'vitest'
import { httpMessage, messageFor, NETWORK } from './errors'

afterEach(() => { vi.unstubAllGlobals() })

it('maps TypeError and offline state to NETWORK', () => {
  expect(messageFor(new TypeError('Failed to fetch'))).toBe(NETWORK)
  expect(messageFor(new Error('Plain failure'))).toBe('Plain failure')
  vi.stubGlobal('navigator', { onLine: false })
  expect(messageFor(new Error('NetworkError when attempting to fetch resource.'))).toBe(NETWORK)
})

it('uses server detail when present and hides status digits otherwise', () => {
  expect(httpMessage(422, 'Resistor value must be positive.', 'Fallback.')).toBe('Resistor value must be positive.')
  const msg502 = httpMessage(502, null, 'Fallback.')
  expect(msg502).not.toMatch(/\d/)
  expect(msg502).toBe('Something went wrong on our side. Try again.')
  const msg429 = httpMessage(429, null, 'Fallback.')
  expect(msg429).not.toMatch(/\d/)
  expect(httpMessage(400, null, 'Could not understand that request.')).toBe('Could not understand that request.')
})
