// Debounced POST of the drawn circuit to /api/check; only the newest answer is delivered.

export type Issue = {
  code: string
  severity: 'error' | 'warning'
  components: string[]
  nodes: string[]
  message: string
  coords: [number, number][]
}

export type CheckResponse = {
  circuit: { components: unknown[] }
  issues: Issue[]
  sim: { ok: boolean; error: string | null }
}

export type CheckLoopOptions = {
  exportCircuit: () => string
  post: (xml: string, signal: AbortSignal) => Promise<CheckResponse>
  onResult: (r: CheckResponse) => void
  onError: (msg: string) => void
  debounceMs?: number
}

export function createCheckLoop(opts: CheckLoopOptions): { trigger(): void; dispose(): void } {
  const { exportCircuit, post, onResult, onError, debounceMs = 300 } = opts
  // Counts requests sent, not triggers: a trigger whose drawing is unchanged must not drop the
  // answer already on its way (CircuitJS calls onanalyze more than once per change).
  let sent = 0
  let lastSent: string | null = null
  let timer: ReturnType<typeof setTimeout> | undefined
  let inFlight: AbortController | null = null

  async function send() {
    const xml = exportCircuit()
    if (xml === lastSent) return
    inFlight?.abort()
    const controller = new AbortController()
    inFlight = controller
    lastSent = xml
    const mine = ++sent
    try {
      const result = await post(xml, controller.signal)
      if (mine === sent) onResult(result)
    } catch (err) {
      if (mine !== sent || controller.signal.aborted) return
      lastSent = null // let the same drawing be sent again
      onError(err instanceof Error ? err.message : String(err))
    }
  }

  return {
    trigger() {
      clearTimeout(timer)
      timer = setTimeout(() => { void send() }, debounceMs)
    },
    dispose() {
      sent++
      clearTimeout(timer)
      inFlight?.abort()
    },
  }
}

// POST /api/check; a non-2xx reply becomes an Error carrying the server's plain `detail`.
export async function postCheck(xml: string, signal: AbortSignal): Promise<CheckResponse> {
  const res = await fetch('/api/check', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ circuitjs: xml }),
    signal,
  })
  const body = await res.json().catch(() => null)
  if (!res.ok) throw new Error(typeof body?.detail === 'string' ? body.detail : `The check failed (HTTP ${res.status}).`)
  return body as CheckResponse
}
