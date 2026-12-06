import { useEffect, useRef, useState } from 'react'
import { About } from './About'
import { createCheckLoop, postCheck, type CheckResponse } from './checkLoop'
import { snapshotSvg, waitForSim, type Sim } from './circuitjs'
import { GALLERY } from './gallery'
import { IssueList } from './IssueList'
import { addMarkers } from './markers'
import { Snapshot } from './Snapshot'
import './app.css'

export default function App() {
  const iframe = useRef<HTMLIFrameElement>(null)
  const loop = useRef<ReturnType<typeof createCheckLoop> | null>(null)
  const [sim, setSim] = useState<Sim | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<CheckResponse | null>(null)
  const [markedSvg, setMarkedSvg] = useState<string | null>(null)
  const [example, setExample] = useState(0)
  const [showAbout, setShowAbout] = useState(false)

  useEffect(() => {
    if (!iframe.current) return
    waitForSim(iframe.current).then(setSim, (err: Error) => setError(err.message))
  }, [])

  useEffect(() => {
    if (!sim) return
    const checks = createCheckLoop({
      exportCircuit: () => sim.exportCircuit(),
      post: postCheck,
      onResult: (r) => {
        setError(null)
        setResult(r)
        snapshotSvg(sim).then((svg) => setMarkedSvg(addMarkers(svg, r.issues)), () => setMarkedSvg(null))
      },
      onError: setError,
    })
    loop.current = checks
    sim.onanalyze = checks.trigger
    return () => { sim.onanalyze = undefined; checks.dispose() }
  }, [sim])

  useEffect(() => {
    if (!sim) return
    sim.importCircuit(GALLERY[example].xml).then(() => loop.current?.trigger())
  }, [sim, example])

  return (
    <div className="app">
      <header>
        <h1>Circuit Sketcher</h1>
        <label>
          Start from an example{' '}
          <select value={example} onChange={(e) => setExample(Number(e.target.value))}>
            {GALLERY.map((g, i) => <option key={g.name} value={i}>{g.name}</option>)}
          </select>
        </label>
        <button type="button" className="link" onClick={() => setShowAbout(!showAbout)}>
          {showAbout ? 'Back' : 'About'}
        </button>
      </header>
      <main>
        {/* An empty `cct` start circuit stops CircuitJS loading its default example after ours. */}
        <iframe ref={iframe} title="CircuitJS" src={`/circuitjs/${__CJS_ENTRY__}?cct=`} />
        <aside>
          {showAbout ? <About /> : (
            <>
              {error && <p role="alert">{error}</p>}
              {result && <IssueList result={result} />}
              {markedSvg && <Snapshot markedSvg={markedSvg} />}
            </>
          )}
        </aside>
      </main>
    </div>
  )
}
