// Drives one agent run, live or replayed, and keeps the drawing in step with it.
import { useCallback, useEffect, useReducer, useRef, useState } from 'react'
import type { Sim } from './circuitjs'
import { httpMessage, messageFor } from './errors'
import type { Decision, EditOp } from './opText'
import { previewXml } from './preview'
import { initialRun, isActive, runReducer } from './runState'
import { HttpError, openStream, type SseEvent } from './runStream'

type Source = (signal: AbortSignal) => AsyncIterable<SseEvent>

export type UseRunOptions = {
  csrf?: string | null
  onHttpError?: (status: number, message: string) => void
  onRunStarted?: () => void
  onNoReplay?: () => void
}

// What the canvas shows while a proposal waits: nothing special, the proposal, or the user's own drawing.
export type PreviewState = { mode: 'none' | 'proposal' | 'current'; error: string | null }
const NO_PREVIEW: PreviewState = { mode: 'none', error: null }

async function createThread(signal: AbortSignal, csrf?: string | null): Promise<string> {
  let res: Response
  try {
    res = await fetch('/api/threads', {
      method: 'POST',
      headers: csrf ? { 'X-CSRF-Token': csrf } : undefined,
      signal,
    })
  } catch (err) {
    if (signal.aborted) throw err
    throw new Error(messageFor(err))
  }
  const body = await res.json().catch(() => null)
  if (!res.ok) {
    throw new HttpError(httpMessage(res.status, body?.detail, 'Could not start a live fix. Try again.'), res.status)
  }
  if (typeof body?.thread_id !== 'string') {
    throw new Error('The server sent a reply this page could not read.')
  }
  return body.thread_id
}

export function useRun(sim: Sim | null, opts: UseRunOptions = {}) {
  const [view, dispatch] = useReducer(runReducer, initialRun)
  const optsRef = useRef(opts)
  useEffect(() => { optsRef.current = opts })
  const controller = useRef<AbortController | null>(null)
  const thread = useRef<string | null>(null)
  const [preview, setPreviewState] = useState<PreviewState>(NO_PREVIEW)
  // The XML the run started from: recorded ops name parts by the ids the importer gave it, which a
  // fresh sim.exportCircuit() can renumber. Earlier rounds' approved ops are added to it for each preview.
  const runXml = useRef('')
  const committed = useRef<EditOp[]>([])
  const approvalOps = useRef<EditOp[]>([])
  const shown = useRef<string | null>(null) // the drawing on the canvas before the preview, for Reject
  const proposed = useRef<string | null>(null)
  const previewMode = useRef<PreviewState['mode']>('none')

  const setPreview = useCallback((next: PreviewState) => { previewMode.current = next.mode; setPreviewState(next) }, [])
  const begin = useCallback((xml: string) => {
    runXml.current = xml
    committed.current = []
    approvalOps.current = []
    shown.current = null
    proposed.current = null
    setPreview(NO_PREVIEW)
  }, [setPreview])

  const cancel = useCallback(() => { controller.current?.abort(); controller.current = null }, [])
  useEffect(() => cancel, [cancel])

  // Puts the user's own drawing back after a preview, exactly as it was exported before it.
  const restore = useCallback(async () => {
    if (sim && previewMode.current === 'proposal' && shown.current !== null) await sim.importCircuit(shown.current)
    shown.current = null
    proposed.current = null
    setPreview(NO_PREVIEW)
  }, [sim, setPreview])

  const commit = useCallback((decision: Decision) => {
    if (decision.type === 'approve') committed.current = [...committed.current, ...approvalOps.current]
    if (decision.type === 'edit') committed.current = [...committed.current, ...decision.ops]
  }, [])

  // Draws the proposal on the canvas. A refused preview leaves the canvas alone and keeps the reason.
  const showProposal = useCallback(async (ops: EditOp[], signal: AbortSignal) => {
    if (!sim) return
    approvalOps.current = ops
    const before = sim.exportCircuit()
    try {
      const xml = await previewXml(runXml.current, [...committed.current, ...ops], signal)
      if (signal.aborted) return
      shown.current = before
      proposed.current = xml
      await sim.importCircuit(xml)
      setPreview({ mode: 'proposal', error: null })
    } catch (err) {
      if (signal.aborted) return
      shown.current = null
      proposed.current = null
      setPreview({ mode: 'none', error: messageFor(err) })
    }
  }, [sim, setPreview])

  const togglePreview = useCallback(async () => {
    const mode = previewMode.current
    if (!sim || mode === 'none' || shown.current === null || proposed.current === null) return
    const next = mode === 'proposal' ? 'current' : 'proposal'
    await sim.importCircuit(next === 'current' ? shown.current : proposed.current)
    setPreview({ mode: next, error: null })
  }, [sim, setPreview])

  // Plays a stream into the view. Canvas work (the preview, the server's update, a put-back) is awaited
  // before the next event is read, so a canvas_update queued behind an approval can never land first.
  const drive = useCallback(async (source: Source, onFail?: (err: unknown) => boolean) => {
    if (!sim) return
    cancel()
    const mine = new AbortController()
    controller.current = mine
    try {
      for await (const event of source(mine.signal)) {
        if (mine.signal.aborted) return
        if (event.event === 'canvas_update') {
          await sim.importCircuit(event.data.circuitjs)
          shown.current = null
          proposed.current = null
          setPreview(NO_PREVIEW)
        } else if (event.event === 'approval') {
          await showProposal(event.data.proposal.ops, mine.signal)
        } else if (event.event === 'decision') { // a replay's recorded decision
          commit(event.data)
          if (event.data.type === 'reject') await restore()
        } else if ((event.event === 'done' || event.event === 'error') && previewMode.current !== 'none') {
          await restore()
        }
        if (mine.signal.aborted) return
        dispatch({ type: 'event', event, at: performance.now() })
      }
      if (!mine.signal.aborted) dispatch({ type: 'ended', at: performance.now() })
    } catch (err) {
      if (mine.signal.aborted) return
      if (previewMode.current !== 'none') await restore()
      if (mine.signal.aborted || onFail?.(err)) return
      const message = messageFor(err)
      if (err instanceof HttpError && (err.status === 401 || err.status === 429)) {
        optsRef.current.onHttpError?.(err.status, message)
      }
      dispatch({ type: 'failed', message, at: performance.now() })
    }
  }, [sim, cancel, setPreview, showProposal, commit, restore])

  const startLive = useCallback(() => {
    if (!sim) return
    const xml = sim.exportCircuit()
    const csrf = optsRef.current.csrf
    const headers = csrf ? { 'X-CSRF-Token': csrf } : undefined
    begin(xml)
    dispatch({ type: 'started', at: performance.now() })
    void drive(async function* (signal) {
      thread.current = await createThread(signal, csrf)
      yield* openStream(
        `/api/threads/${thread.current}/runs`,
        { circuitjs: xml, request: 'fix' },
        signal,
        headers,
        () => optsRef.current.onRunStarted?.(),
      )
    })
  }, [sim, drive, begin])

  // A replay is only offered for the unedited example; a missing replay file is a 404.
  const startReplay = useCallback((galleryId: string, xml: string) => {
    begin(xml)
    dispatch({ type: 'started', at: performance.now() })
    void drive((signal) => openStream(`/api/replays/${encodeURIComponent(galleryId)}`, undefined, signal), (err) => {
      if (!(err instanceof HttpError) || err.status !== 404) return false
      dispatch({ type: 'reset' })
      optsRef.current.onNoReplay?.()
      return true
    })
  }, [drive, begin])

  // A reject puts the drawing back before the run resumes, so the next round's preview cannot race it.
  const decide = useCallback(async (decision: Decision) => {
    if (!thread.current) return
    const id = thread.current
    const csrf = optsRef.current.csrf
    const headers = csrf ? { 'X-CSRF-Token': csrf } : undefined
    commit(decision)
    dispatch({ type: 'decided', decision })
    if (decision.type === 'reject') await restore()
    void drive((signal) => openStream(`/api/threads/${id}/resume`, decision, signal, headers))
  }, [drive, commit, restore])

  const notice = useCallback((text: string) => { cancel(); begin(''); dispatch({ type: 'notice', text }) }, [cancel, begin])
  const reset = useCallback(() => { cancel(); begin(''); dispatch({ type: 'reset' }) }, [cancel, begin])

  return { view, active: isActive(view), preview, togglePreview, startLive, startReplay, decide, notice, reset }
}
