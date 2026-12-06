import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { createCheckLoop } from './checkLoop'

beforeEach(() => { vi.useFakeTimers() })
afterEach(() => { vi.useRealTimers() })

it('delivers only the newest result', async () => {
  const results: string[] = []
  let n = 0
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const post = (xml: string) => new Promise<any>(r => setTimeout(() => r({ tag: xml }), xml === 'a' ? 500 : 10))
  const loop = createCheckLoop({
    exportCircuit: () => ['a', 'b'][n++], post,
    onResult: r => results.push((r as unknown as { tag: string }).tag), onError: () => {}, debounceMs: 0,
  })
  loop.trigger(); await vi.advanceTimersByTimeAsync(1)
  loop.trigger(); await vi.advanceTimersByTimeAsync(1000)
  expect(results).toEqual(['b'])
})

it('skips unchanged exports', async () => {
  const post = vi.fn(async () => ({}))
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const loop = createCheckLoop({ exportCircuit: () => 'same', post: post as any, onResult: () => {}, onError: () => {}, debounceMs: 0 })
  loop.trigger(); await vi.advanceTimersByTimeAsync(1)
  loop.trigger(); await vi.advanceTimersByTimeAsync(1)
  expect(post).toHaveBeenCalledTimes(1)
})

it('debounces bursts', async () => {
  let n = 0
  const post = vi.fn(async () => ({}))
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const loop = createCheckLoop({ exportCircuit: () => String(n++), post: post as any, onResult: () => {}, onError: () => {} })
  for (let i = 0; i < 10; i++) { loop.trigger(); await vi.advanceTimersByTimeAsync(20) }
  await vi.advanceTimersByTimeAsync(400)
  expect(post).toHaveBeenCalledTimes(1)
})

it('reports a failed request and does not deliver it', async () => {
  const errors: string[] = []
  const results: unknown[] = []
  const loop = createCheckLoop({
    exportCircuit: () => 'x', post: async () => { throw new Error('down') },
    onResult: r => results.push(r), onError: m => errors.push(m), debounceMs: 0,
  })
  loop.trigger(); await vi.advanceTimersByTimeAsync(1)
  expect(errors).toEqual(['down']) ; expect(results).toEqual([])
})

it('retries the same export after a failure', async () => {
  let fail = true
  const post = vi.fn(async () => { if (fail) throw new Error('down'); return {} })
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const loop = createCheckLoop({ exportCircuit: () => 'x', post: post as any, onResult: () => {}, onError: () => {}, debounceMs: 0 })
  loop.trigger(); await vi.advanceTimersByTimeAsync(1)
  fail = false
  loop.trigger(); await vi.advanceTimersByTimeAsync(1)
  expect(post).toHaveBeenCalledTimes(2)
})

it('keeps the in-flight result when a later trigger finds the same drawing', async () => {
  const results: unknown[] = []
  const post = vi.fn(() => new Promise<never>(r => setTimeout(() => r({ ok: 1 } as never), 100)))
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const loop = createCheckLoop({ exportCircuit: () => 'same', post: post as any, onResult: r => results.push(r), onError: () => {}, debounceMs: 0 })
  loop.trigger(); await vi.advanceTimersByTimeAsync(1)
  loop.trigger(); await vi.advanceTimersByTimeAsync(200)
  expect(post).toHaveBeenCalledTimes(1)
  expect(results).toEqual([{ ok: 1 }])
})
