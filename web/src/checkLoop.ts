// Debounced POST of the drawn circuit to /api/check; only the newest answer is delivered.
import { httpMessage, messageFor } from './errors'

export type Issue = {
  code: string
  severity: 'error' | 'warning'
  components: string[]
  nodes: string[]
  message: string
  coords: [number, number][]
}

// A value ngspice returned for one part; LED current and capacitor voltage are magnitudes.
export type Measurement = {
  component: string
  quantity: 'current' | 'power' | 'voltage'
  value: number
  unit: 'A' | 'W' | 'V'
  limit: number | null
}

export type CheckResponse = {
  circuit: { components: unknown[] }
  issues: Issue[]
  sim: { ok: boolean; error: string | null }
  measurements: Measurement[] // empty when the simulator did not run
}

export type CheckLoopOptions = {
  exportCircuit: () => string
  post: (xml: string, signal: AbortSignal) => Promise<CheckResponse>
  onResult: (r: CheckResponse) => void
  onError: (msg: string) => void
  debounceMs?: number
}

export type CheckLoop = { trigger(): void; pause(): void; resume(): void; reset(): void; dispose(): void }

export function createCheckLoop(opts: CheckLoopOptions): CheckLoop {
  const { exportCircuit, post, onResult, onError, debounceMs = 300 } = opts
  // Counts requests sent, not triggers: a trigger whose drawing is unchanged must not drop the
  // answer already on its way (CircuitJS calls onanalyze more than once per change).
  let sent = 0
  let lastSent: string | null = null
  let timer: ReturnType<typeof setTimeout> | undefined
  let inFlight: AbortController | null = null
  let paused = false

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
      onError(messageFor(err))
    }
  }

  return {
    trigger() {
      if (paused) return
      clearTimeout(timer)
      timer = setTimeout(() => { void send() }, debounceMs)
    },
    // While an agent run edits the drawing, no check is sent and no late reply is shown.
    pause() {
      paused = true
      sent++
      lastSent = null // the dropped reply must be asked for again on resume
      clearTimeout(timer)
      inFlight?.abort()
    },
    resume() {
      if (!paused) return
      paused = false
      this.trigger()
    },
    reset() {
      sent++
      lastSent = null
      clearTimeout(timer)
      inFlight?.abort()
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
  let res: Response
  try {
    res = await fetch('/api/check', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ circuitjs: xml }),
      signal,
    })
  } catch (err) {
    if (signal.aborted) throw err
    throw new Error(messageFor(err))
  }
  const body = await res.json().catch(() => null)
  if (!res.ok) throw new Error(httpMessage(res.status, body?.detail, 'The check could not be completed. Try again.'))
  return body as CheckResponse
}
