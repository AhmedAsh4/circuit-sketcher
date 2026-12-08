// Drives one agent run, live or replayed, and keeps the drawing in step with it.
import { useCallback, useEffect, useReducer, useRef } from 'react'
import type { Sim } from './circuitjs'
import type { Decision } from './opText'
import { initialRun, isActive, runReducer } from './runState'
import { HttpError, openStream, type SseEvent } from './runStream'

export const SIGN_IN_NOTICE = 'Live fixes need sign-in, coming soon. Load an example to watch a replay.'

type Source = (signal: AbortSignal) => AsyncIterable<SseEvent>

async function createThread(signal: AbortSignal): Promise<string> {
  const res = await fetch('/api/threads', { method: 'POST', signal })
  const body = await res.json().catch(() => null)
  if (!res.ok || typeof body?.thread_id !== 'string') {
    throw new Error(typeof body?.detail === 'string' ? body.detail : `Could not start a run (HTTP ${res.status}).`)
  }
  return body.thread_id
}

export function useRun(sim: Sim | null) {
  const [view, dispatch] = useReducer(runReducer, initialRun)
  const controller = useRef<AbortController | null>(null)
  const thread = useRef<string | null>(null)

  const cancel = useCallback(() => { controller.current?.abort(); controller.current = null }, [])
  useEffect(() => cancel, [cancel])

  // Plays a stream into the view. Canvas updates go to CircuitJS before the next event is read.
  const drive = useCallback(async (source: Source, onFail?: (err: unknown) => boolean) => {
    if (!sim) return
    cancel()
    const mine = new AbortController()
    controller.current = mine
    try {
      for await (const event of source(mine.signal)) {
        if (mine.signal.aborted) return
        if (event.event === 'canvas_update') await sim.importCircuit(event.data.circuitjs)
        dispatch({ type: 'event', event, at: performance.now() })
      }
      if (!mine.signal.aborted) dispatch({ type: 'ended', at: performance.now() })
    } catch (err) {
      if (mine.signal.aborted || onFail?.(err)) return
      dispatch({ type: 'failed', message: err instanceof Error ? err.message : String(err), at: performance.now() })
    }
  }, [sim, cancel])

  const startLive = useCallback(() => {
    if (!sim) return
    dispatch({ type: 'started', at: performance.now() })
    void drive(async function* (signal) {
      thread.current = await createThread(signal)
      yield* openStream(`/api/threads/${thread.current}/runs`, { circuitjs: sim.exportCircuit(), request: 'fix' }, signal)
    })
  }, [sim, drive])

  // A replay is only offered for the unedited example; a missing replay file is a 404.
  const startReplay = useCallback((galleryId: string) => {
    dispatch({ type: 'started', at: performance.now() })
    void drive((signal) => openStream(`/api/replays/${encodeURIComponent(galleryId)}`, undefined, signal), (err) => {
      if (!(err instanceof HttpError) || err.status !== 404) return false
      dispatch({ type: 'notice', text: SIGN_IN_NOTICE })
      return true
    })
  }, [drive])

  const decide = useCallback((decision: Decision) => {
    if (!thread.current) return
    dispatch({ type: 'decided', decision })
    void drive((signal) => openStream(`/api/threads/${thread.current}/resume`, decision, signal))
  }, [drive])

  const notice = useCallback((text: string) => { cancel(); dispatch({ type: 'notice', text }) }, [cancel])
  const reset = useCallback(() => { cancel(); dispatch({ type: 'reset' }) }, [cancel])

  return { view, active: isActive(view), startLive, startReplay, decide, notice, reset }
}
