import { useEffect, useRef, useState } from 'react'
import { About } from './About'
import { waitForSim, type Sim } from './circuitjs'
import { GALLERY } from './gallery'
import './app.css'

export default function App() {
  const iframe = useRef<HTMLIFrameElement>(null)
  const [sim, setSim] = useState<Sim | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [example, setExample] = useState(0)
  const [showAbout, setShowAbout] = useState(false)

  useEffect(() => {
    if (!iframe.current) return
    waitForSim(iframe.current).then(setSim, (err: Error) => setLoadError(err.message))
  }, [])

  useEffect(() => {
    sim?.importCircuit(GALLERY[example].xml)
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
          {loadError && <p role="alert">{loadError}</p>}
          {showAbout && <About />}
        </aside>
      </main>
    </div>
  )
}
