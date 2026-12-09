// The drawing a proposal's ops would produce, drawn by the server (POST /api/preview).
import { httpMessage, messageFor } from './errors'
import type { EditOp } from './opText'

// Posts the run's own XML and the ops; a refused op becomes an Error carrying the server's plain reason.
export async function previewXml(xml: string, ops: EditOp[], signal?: AbortSignal): Promise<string> {
  let res: Response
  try {
    res = await fetch('/api/preview', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ circuitjs: xml, ops }),
      signal,
    })
  } catch (err) {
    if (signal?.aborted) throw err
    throw new Error(messageFor(err))
  }
  const body = await res.json().catch(() => null)
  if (!res.ok) throw new Error(httpMessage(res.status, body?.detail, 'The preview could not be drawn. Try again.'))
  if (typeof body?.circuitjs !== 'string') throw new Error('The server sent a reply this page could not read.')
  return body.circuitjs
}
