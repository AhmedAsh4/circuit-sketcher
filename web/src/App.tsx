import { useEffect, useRef, useState } from 'react'
import { About } from './About'
import { createCheckLoop, postCheck, type CheckLoop, type CheckResponse } from './checkLoop'
import { snapshotSvg, waitForSim, type Sim } from './circuitjs'
import { GALLERY } from './gallery'
import { IssueList } from './IssueList'
import { addMarkers } from './markers'
import { RunPanel } from './RunPanel'
import { Snapshot } from './Snapshot'
import { SIGN_IN_NOTICE, useRun } from './useRun'
import './app.css'

export default function App() {
  const iframe = useRef<HTMLIFrameElement>(null)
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
  const run = useRun(sim)
  const { active, reset } = run

  useEffect(() => {
    if (!iframe.current) return
    waitForSim(iframe.current).then(setSim, (err: Error) => setError(err.message))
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
        baseline.current ??= lastExport.current
        setError(null)
        setStale(false)
        setResult(r)
        snapshotSvg(sim).then((svg) => setMarkedSvg(addMarkers(svg, r.issues)), () => setMarkedSvg(null))
      },
      onError: setError,
    })
    loop.current = checks
    sim.onanalyze = checks.trigger
    return () => { sim.onanalyze = undefined; checks.dispose() }
  }, [sim])

  // The agent edits the drawing while a run is active, so no checks run until it ends.
  useEffect(() => {
    if (active) loop.current?.pause(); else loop.current?.resume()
  }, [active, sim])

  useEffect(() => {
    if (!sim) return
    reset()
    baseline.current = null
    sim.importCircuit(GALLERY[example].xml).then(() => loop.current?.trigger())
  }, [sim, example, reset])

  const hasError = result?.issues.some((i) => i.severity === 'error') ?? false

  function fixIt() {
    if (!sim) return
    const edited = baseline.current !== null && sim.exportCircuit() !== baseline.current
    if (!liveRuns && edited) return run.notice(SIGN_IN_NOTICE)
    setStale(true) // the issue list is out of date until the check after the run
    if (liveRuns) run.startLive()
    else run.startReplay(GALLERY[example].id)
  }

  return (
    <div className="app">
      <header>
        <h1>Circuit Sketcher</h1>
        <label>
          Start from an example{' '}
          <select value={example} disabled={active} onChange={(e) => setExample(Number(e.target.value))}>
            {GALLERY.map((g, i) => <option key={g.name} value={i}>{g.name}</option>)}
          </select>
        </label>
        <button type="button" className="link" onClick={() => setShowAbout(!showAbout)}>
          {showAbout ? 'Back' : 'About'}
        </button>
      </header>
      <main>
        <div className="stage">
          {/* An empty `cct` start circuit stops CircuitJS loading its default example after ours. */}
          <iframe ref={iframe} title="CircuitJS" src={`/circuitjs/${__CJS_ENTRY__}?cct=`} />
          {active && <div className="overlay" role="status"><span>Read-only while the agent works</span></div>}
        </div>
        <aside>
          {showAbout ? <About /> : (
            <>
              {error && <p role="alert">{error}</p>}
              {hasError && !active && !stale && (
                <button type="button" className="fix" onClick={fixIt}>Fix it</button>
              )}
              <RunPanel view={run.view} onDecision={run.decide} />
              {result && <IssueList result={result} />}
              {markedSvg && <Snapshot markedSvg={markedSvg} />}
            </>
          )}
        </aside>
      </main>
    </div>
  )
}
