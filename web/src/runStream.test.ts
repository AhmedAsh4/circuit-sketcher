import { afterEach, expect, it, vi } from 'vitest'
import { NETWORK } from './errors'
import { openStream, parseSse } from './runStream'

async function* chunks(...parts: string[]) { for (const p of parts) yield p }
async function collect<T>(it: AsyncIterable<T>): Promise<T[]> {
  const out: T[] = []
  for await (const x of it) out.push(x)
  return out
}

afterEach(() => { vi.unstubAllGlobals() })

it('joins an event split across chunk boundaries', async () => {
  const parts = ['event: no', 'de\ndata: {"name":"che', 'ck"}\n\n']
  expect(await collect(parseSse(chunks(...parts)))).toEqual([{ event: 'node', data: { name: 'check' } }])
})

it('yields several events from one chunk and ignores a trailing partial one', async () => {
  const text = 'event: node\ndata: {"name":"a"}\n\nevent: token\ndata: {"text":"hi"}\n\nevent: node\ndata: {"na'
  expect(await collect(parseSse(chunks(text)))).toEqual([
    { event: 'node', data: { name: 'a' } },
    { event: 'token', data: { text: 'hi' } },
  ])
})

it('accepts CRLF line ends and comment lines', async () => {
  const text = ': keepalive\r\n\r\nevent: done\r\ndata: {"outcome":"x"}\r\n\r\n'
  expect(await collect(parseSse(chunks(text)))).toEqual([{ event: 'done', data: { outcome: 'x' } }])
})

it('turns unreadable data into an error event', async () => {
  const [ev] = await collect(parseSse(chunks('event: node\ndata: {oops\n\n')))
  expect(ev.event).toBe('error')
  expect(typeof ev.data.detail).toBe('string')
})

function streamOf(text: string): ReadableStream<Uint8Array> {
  const bytes = new TextEncoder().encode(text)
  return new ReadableStream({ start(c) { c.enqueue(bytes.slice(0, 7)); c.enqueue(bytes.slice(7)); c.close() } })
}

it('POSTs when given a body and parses the reply', async () => {
  const fetchMock = vi.fn(async () => new Response(streamOf('event: node\ndata: {"name":"check"}\n\n'), { status: 200 }))
  vi.stubGlobal('fetch', fetchMock)
  const events = await collect(openStream('/api/x', { a: 1 }))
  expect(events).toEqual([{ event: 'node', data: { name: 'check' } }])
  const init = (fetchMock.mock.calls[0] as unknown as [string, RequestInit])[1]
  expect(init.method).toBe('POST')
  expect(init.body).toBe('{"a":1}')
})

it('GETs when there is no body', async () => {
  const fetchMock = vi.fn(async () => new Response(streamOf(''), { status: 200 }))
  vi.stubGlobal('fetch', fetchMock)
  await collect(openStream('/api/replays/x'))
  const init = (fetchMock.mock.calls[0] as unknown as [string, RequestInit])[1]
  expect(init.method).toBe('GET')
  expect(init.body).toBeUndefined()
})

it('throws the server detail with the status on a non-2xx reply', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => new Response('{"detail":"No such replay."}', { status: 404 })))
  const err = await collect(openStream('/api/replays/x')).catch((e: unknown) => e)
  expect(err).toBeInstanceOf(Error)
  expect((err as Error).message).toBe('No such replay.')
  expect((err as { status?: number }).status).toBe(404)
})

it('merges extra headers on POST, calls onOpen, and translates network and 5xx errors', async () => {
  const fetchMock = vi.fn(async () => new Response(streamOf('event: done\ndata: {"outcome":"ok","edits":[]}\n\n'), { status: 200 }))
  vi.stubGlobal('fetch', fetchMock)
  const onOpen = vi.fn()
  await collect(openStream('/api/threads/t1/runs', { a: 1 }, undefined, { 'X-CSRF-Token': 'tok' }, onOpen))
  expect(onOpen).toHaveBeenCalledTimes(1)
  const init = (fetchMock.mock.calls[0] as unknown as [string, RequestInit])[1]
  expect((init.headers as Record<string, string>)['X-CSRF-Token']).toBe('tok')

  vi.stubGlobal('fetch', vi.fn(async () => new Response('oops', { status: 502 })))
  const err502 = await collect(openStream('/api/x', {})).catch((e: unknown) => e)
  expect((err502 as Error).message).not.toMatch(/HTTP\s*\d/i)

  vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('Failed to fetch') }))
  const netErr = await collect(openStream('/api/x', {})).catch((e: unknown) => e)
  expect((netErr as Error).message).toBe(NETWORK)
})
