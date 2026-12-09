import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { createCheckLoop, postCheck } from './checkLoop'
import { NETWORK } from './errors'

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

it('does nothing while paused and checks again once resumed', async () => {
  const post = vi.fn(async () => ({}))
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const loop = createCheckLoop({ exportCircuit: () => 'same', post: post as any, onResult: () => {}, onError: () => {}, debounceMs: 0 })
  loop.pause()
  loop.trigger(); await vi.advanceTimersByTimeAsync(10)
  expect(post).not.toHaveBeenCalled()
  loop.resume(); await vi.advanceTimersByTimeAsync(10)
  expect(post).toHaveBeenCalledTimes(1)
})

it('drops a reply that was in flight when it paused, and asks again on resume', async () => {
  const results: unknown[] = []
  const post = vi.fn(() => new Promise<unknown>((r) => setTimeout(() => r({ ok: 1 }), 100)))
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const loop = createCheckLoop({ exportCircuit: () => 'same', post: post as any, onResult: (r) => results.push(r), onError: () => {}, debounceMs: 0 })
  loop.trigger(); await vi.advanceTimersByTimeAsync(10)
  loop.pause(); await vi.advanceTimersByTimeAsync(500)
  expect(results).toEqual([])
  loop.resume(); await vi.advanceTimersByTimeAsync(500)
  expect(post).toHaveBeenCalledTimes(2)
  expect(results).toEqual([{ ok: 1 }])
})

it('resume without a pause does not check', async () => {
  const post = vi.fn(async () => ({}))
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const loop = createCheckLoop({ exportCircuit: () => 'same', post: post as any, onResult: () => {}, onError: () => {}, debounceMs: 0 })
  loop.resume(); await vi.advanceTimersByTimeAsync(10)
  expect(post).not.toHaveBeenCalled()
})

it('postCheck maps network TypeError to NETWORK and hides 502 status codes', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('Failed to fetch') }))
  await expect(postCheck('<cir/>', new AbortController().signal)).rejects.toThrow(NETWORK)

  vi.stubGlobal('fetch', vi.fn(async () => new Response('bad gateway', { status: 502 })))
  const msg = await postCheck('<cir/>', new AbortController().signal).catch((e: unknown) => (e as Error).message)
  expect(msg).not.toMatch(/HTTP\s*5\d\d/i)
  vi.unstubAllGlobals()
})

it('reset clears lastSent so re-loading the previous drawing checks again', async () => {
  const post = vi.fn(async () => ({}))
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const loop = createCheckLoop({ exportCircuit: () => 'same', post: post as any, onResult: () => {}, onError: () => {}, debounceMs: 0 })
  loop.trigger(); await vi.advanceTimersByTimeAsync(1)
  expect(post).toHaveBeenCalledTimes(1)
  loop.reset()
  loop.trigger(); await vi.advanceTimersByTimeAsync(1)
  expect(post).toHaveBeenCalledTimes(2)
})
