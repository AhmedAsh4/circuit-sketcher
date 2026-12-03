// The CircuitJS iframe API, as far as Circuit Sketcher uses it (see docs/spikes/circuitjs-api.md).
export type Sim = {
  exportCircuit(): string
  importCircuit(text: string): Promise<void>
  getCircuitAsSVG(): void
  setSimRunning(b: boolean): void
  onanalyze?: () => void
  onsvgrendered?: (sim: Sim, svg: string) => void
}

type SimWindow = { CircuitJS1?: Sim; oncircuitjsloaded?: (sim: Sim) => void }

const POLL_MS = 25

// Resolves with the sim once it exists. The iframe swaps its window on navigation, so the
// hook alone can be lost; polling the current window covers that.
export function waitForSim(iframe: HTMLIFrameElement, timeoutMs = 10000): Promise<Sim> {
  return new Promise((resolve, reject) => {
    let hooked: SimWindow | null = null
    const finish = (sim: Sim) => { clearInterval(poll); clearTimeout(timer); resolve(sim) }
    const check = () => {
      const win = iframe.contentWindow as unknown as SimWindow | null
      if (!win) return
      if (win.CircuitJS1) return finish(win.CircuitJS1)
      if (hooked !== win) { hooked = win; win.oncircuitjsloaded = finish }
    }
    const poll = setInterval(check, POLL_MS)
    const timer = setTimeout(() => { clearInterval(poll); reject(new Error('CircuitJS did not load')) }, timeoutMs)
    check()
  })
}

// The circuit drawn as SVG, from CircuitJS's asynchronous renderer.
export function snapshotSvg(sim: Sim, timeoutMs = 1000): Promise<string> {
  return new Promise((resolve, reject) => {
    const previous = sim.onsvgrendered
    const done = () => { clearTimeout(timer); sim.onsvgrendered = previous }
    const timer = setTimeout(() => { done(); reject(new Error('CircuitJS rendered no SVG')) }, timeoutMs)
    sim.onsvgrendered = (_s, svg) => { done(); resolve(svg) }
    sim.getCircuitAsSVG()
  })
}
