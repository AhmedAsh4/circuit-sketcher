import { useEffect, useRef, useState } from 'react'
import { About } from './About'
import { createCheckLoop, postCheck, type CheckLoop, type CheckResponse } from './checkLoop'
import { circuitjsUrl, skinCircuitJS, snapshotSvg, stripSimState, waitForSim, type Sim } from './circuitjs'
import { GALLERY } from './gallery'
import { Inspector } from './Inspector'
import { addMarkers } from './markers'
import { touchedParts } from './opText'
import { ProofPanel } from './ProofPanel'
import { TopBar } from './TopBar'
import { useFrameFocus } from './useFrameFocus'
import { useRun } from './useRun'
import './app.css'

const SIGN_IN_NOTICE = 'Live fixes need sign-in, coming soon. Load an example to watch a replay.'

const WORKING = 'The agent is working. The drawing is read-only until it finishes'
const WAITING = 'Waiting for your approval. The drawing is read-only until it finishes'

// The check taken when Fix it was clicked, and the parts the approved ops name, until the check after the run.
type Pending = { before: CheckResponse | null; touched: Set<string>; started: boolean }
type Proof = { before: CheckResponse | null; after: CheckResponse; touched: string[] }

export default function App() {
  const iframe = useRef<HTMLIFrameElement>(null)
  useFrameFocus(iframe)
  const loop = useRef<CheckLoop | null>(null)
  // The drawing as CircuitJS exports it once the example has loaded; a different export means the user edited.
  const lastExport = useRef<string | null>(null)
  const baseline = useRef<string | null>(null)
  const [sim, setSim] = useState<Sim | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<CheckResponse | null>(null)
  const [stale, setStale] = useState(false)
  const [markedSvg, setMarkedSvg] = useState<string | null>(null)
  const [example, setExample] = useState(0)
  const [showAbout, setShowAbout] = useState(false)
  const [liveRuns, setLiveRuns] = useState(false)
  const [proof, setProof] = useState<Proof | null>(null)
  const pending = useRef<Pending | null>(null)
  const activeRef = useRef(false)
  const statusRef = useRef<string>('idle')
  const run = useRun(sim, { onNoReplay: () => run.notice(SIGN_IN_NOTICE) })
  const { active, reset } = run
  const { view, preview } = run

  useEffect(() => {
    const frame = iframe.current
    if (!frame) return
    waitForSim(frame).then((s) => { skinCircuitJS(frame); setSim(s) }, (err: Error) => setError(err.message))
  }, [])

  useEffect(() => {
    fetch('/api/config').then((r) => r.json()).then((c) => setLiveRuns(c?.live_runs === true), () => setLiveRuns(false))
  }, [])

  useEffect(() => {
    if (!sim) return
    const checks = createCheckLoop({
      exportCircuit: () => (lastExport.current = sim.exportCircuit()),
      post: postCheck,
      onResult: (r) => {
        baseline.current ??= lastExport.current ? stripSimState(lastExport.current) : null
        const p = pending.current
        // The first check after a finished run is the proof's "after"; a rejected or failed run proves nothing.
        if (p?.started && !activeRef.current) {
          pending.current = null
          if (statusRef.current === 'done' && p.touched.size > 0) setProof({ before: p.before, after: r, touched: [...p.touched] })
        }
        setError(null)
        setStale(false)
        setResult(r)
        snapshotSvg(sim).then((svg) => setMarkedSvg(addMarkers(svg, r.issues)), () => setMarkedSvg(null))
      },
      onError: (err) => {
        pending.current = null
        setStale(false)
        setError(err)
      },
    })
    loop.current = checks
    sim.onanalyze = checks.trigger
    return () => { sim.onanalyze = undefined; checks.dispose() }
  }, [sim])

  // The agent edits the drawing while a run is active, so no checks run until it ends.
  useEffect(() => {
    activeRef.current = active
    if (active && pending.current) pending.current.started = true
    if (active) loop.current?.pause(); else loop.current?.resume()
  }, [active, sim])

  useEffect(() => { statusRef.current = view.status }, [view.status])

  // The parts the approved ops name; a rejected round names none.
  useEffect(() => {
    const { approval } = view
    const decision = approval?.decision
    if (!pending.current || !approval || !decision || decision.type === 'reject') return
    for (const id of touchedParts(decision.type === 'edit' ? decision.ops : approval.proposal.ops)) pending.current.touched.add(id)
  }, [view])

  useEffect(() => {
    if (!sim) return
    let cancelled = false
    reset()
    baseline.current = null
    sim.importCircuit(GALLERY[example].xml).then(() => {
      if (cancelled) return
      baseline.current = stripSimState(sim.exportCircuit())
      loop.current?.trigger()
    })
    return () => { cancelled = true }
  }, [sim, example, reset])

  const hasError = result?.issues.some((i) => i.severity === 'error') ?? false

  function fixIt() {
    if (!sim) return
    setProof(null)
    const edited = baseline.current !== null && stripSimState(sim.exportCircuit()) !== baseline.current
    if (!liveRuns && edited) return run.notice(SIGN_IN_NOTICE)
    setStale(true) // the issue list is out of date until the check after the run
    pending.current = { before: result, touched: new Set(), started: false }
    if (liveRuns) run.startLive()
    else run.startReplay(GALLERY[example].id, GALLERY[example].xml)
  }

  const awaiting = view.status === 'awaiting'
  const showing = awaiting && preview.mode !== 'none'
  const band = showing ? (preview.mode === 'proposal' ? 'Showing the proposed fix' : 'Showing the current drawing')
    : awaiting ? WAITING : WORKING

  return (
    <div className="app">
      <TopBar examples={GALLERY} example={example} locked={active} liveRuns={liveRuns} showAbout={showAbout}
        onExample={(next) => {
          pending.current = null
          setProof(null)
          setResult(null)
          setMarkedSvg(null)
          setError(null)
          setStale(false)
          setExample(next)
        }} onAbout={() => setShowAbout(!showAbout)} />
      <main>
        <div className="stage">
          <iframe ref={iframe} title="CircuitJS" src={circuitjsUrl(__CJS_ENTRY__)} />
          {active && <div className="overlay" role="status"><span className="band">{band}</span></div>}
          {showing && (
            <button type="button" className="band-toggle" onClick={() => void run.togglePreview()}>
              {preview.mode === 'proposal' ? 'Show current drawing' : 'Show the proposed fix'}
            </button>
          )}
        </div>
        <aside>
          {showAbout ? <About /> : (
            <Inspector view={view} result={result} error={error} markedSvg={markedSvg}
              canFix={hasError && !active && !stale} onFix={fixIt} onDecision={run.decide}
              previewNote={preview.error}
              proof={proof && <ProofPanel before={proof.before} after={proof.after} touched={proof.touched} />} />
          )}
        </aside>
      </main>
    </div>
  )
}
