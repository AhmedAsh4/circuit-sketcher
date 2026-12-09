// Server-sent events over fetch: POST /api/threads/... streams cannot use EventSource.
import { httpMessage, messageFor } from './errors'

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type SseEvent = { event: string; data: any }

const BAD_EVENT = 'The server sent a reply this page could not read.'

export class HttpError extends Error {
  status: number
  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

function parseBlock(block: string): SseEvent | null {
  let event = 'message'
  const data: string[] = []
  for (const line of block.split('\n')) {
    if (line === '' || line.startsWith(':')) continue
    const colon = line.indexOf(':')
    const field = colon < 0 ? line : line.slice(0, colon)
    const value = colon < 0 ? '' : line.slice(colon + 1).replace(/^ /, '')
    if (field === 'event') event = value
    else if (field === 'data') data.push(value)
  }
  if (data.length === 0) return null
  try {
    return { event, data: JSON.parse(data.join('\n')) }
  } catch {
    return { event: 'error', data: { detail: BAD_EVENT } }
  }
}

// Events end at a blank line and may be split anywhere across chunks.
export async function* parseSse(chunks: AsyncIterable<string>): AsyncIterable<SseEvent> {
  let buffer = ''
  for await (const chunk of chunks) {
    buffer = (buffer + chunk).replace(/\r\n?/g, '\n')
    let end: number
    while ((end = buffer.indexOf('\n\n')) >= 0) {
      const parsed = parseBlock(buffer.slice(0, end))
      buffer = buffer.slice(end + 2)
      if (parsed) yield parsed
    }
  }
}

async function* decoded(body: ReadableStream<Uint8Array>): AsyncIterable<string> {
  const reader = body.getReader()
  const decoder = new TextDecoder()
  try {
    for (;;) {
      const { done, value } = await reader.read()
      if (done) break
      yield decoder.decode(value, { stream: true })
    }
    yield decoder.decode()
  } finally {
    await reader.cancel().catch(() => {})
  }
}

// POSTs `body` as JSON when given, else GETs. A non-2xx reply throws an HttpError with the
// server's plain `detail` or a friendly message.
export async function* openStream(
  url: string,
  body?: unknown,
  signal?: AbortSignal,
  headers?: Record<string, string>,
  onOpen?: () => void,
): AsyncIterable<SseEvent> {
  let res: Response
  try {
    res = await fetch(url, body === undefined
      ? (headers ? { method: 'GET', headers, signal } : { method: 'GET', signal })
      : { method: 'POST', headers: { 'Content-Type': 'application/json', ...headers }, body: JSON.stringify(body), signal })
  } catch (err) {
    if (signal?.aborted) throw err
    throw new Error(messageFor(err))
  }
  if (!res.ok) {
    const detail = await res.json().then((b) => (typeof b?.detail === 'string' ? b.detail : null), () => null)
    throw new HttpError(httpMessage(res.status, detail, 'The request failed. Try again.'), res.status)
  }
  if (!res.body) throw new HttpError('The server sent no stream.', res.status)
  onOpen?.()
  yield* parseSse(decoded(res.body))
}
