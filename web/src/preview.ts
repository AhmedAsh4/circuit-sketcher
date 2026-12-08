// The drawing a proposal's ops would produce, drawn by the server (POST /api/preview).
import type { EditOp } from './opText'

// Posts the run's own XML and the ops; a refused op becomes an Error carrying the server's plain reason.
export async function previewXml(xml: string, ops: EditOp[], signal?: AbortSignal): Promise<string> {
  const res = await fetch('/api/preview', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ circuitjs: xml, ops }),
    signal,
  })
  const body = await res.json().catch(() => null)
  if (!res.ok) throw new Error(typeof body?.detail === 'string' ? body.detail : `The preview failed (HTTP ${res.status}).`)
  if (typeof body?.circuitjs !== 'string') throw new Error('The server sent a reply this page could not read.')
  return body.circuitjs
}
