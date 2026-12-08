// The CircuitJS iframe API, as far as Circuit Sketcher uses it (see docs/spikes/circuitjs-api.md).
import plexSans400 from '@fontsource/ibm-plex-sans/files/ibm-plex-sans-latin-400-normal.woff2?url'
import plexSans500 from '@fontsource/ibm-plex-sans/files/ibm-plex-sans-latin-500-normal.woff2?url'

// Tokens from styles/tokens.css, converted once from OKLCH to sRGB hex for places CSS cannot
// reach: the CircuitJS URL and the snapshot SVG (an <img>, so page variables do not apply).
export const TOKEN_HEX = {
  ink: '#0d3970', // --color-ink
  pencil: '#a50002', // --color-pencil
  success: '#21763c', // --color-success
  error: '#be2323', // --color-error
  select: '#0073cf', // --color-select
  current: '#e2e9ee', // --color-paper-3
} as const

// CircuitJS accepts only #rrggbb here: any other string keeps the text but leaves red, green
// and blue at 0, so every wire would draw black (Color.ts in the pinned source).
export const CJS_COLORS = {
  neutralColor: TOKEN_HEX.ink, // wires near 0 V, which is most of a drawing
  positiveColor: TOKEN_HEX.success,
  negativeColor: TOKEN_HEX.error,
  selectColor: TOKEN_HEX.select,
  currentColor: TOKEN_HEX.current,
} as const

// An empty `cct` start circuit stops CircuitJS loading its default example after ours.
export function circuitjsUrl(entry: string): string {
  const params = new URLSearchParams({ cct: '', whiteBackground: 'true', hideSidebar: 'true', ...CJS_COLORS })
  return `/circuitjs/${entry}?${params}`
}

const SKIN_HREF = '/circuitjs-skin.css'

// The iframe is its own document, so the page's fonts and styles do not reach it. One link to
// the skin (fonts, colours and borders only) and the Plex Sans faces its menus use.
export function skinCircuitJS(iframe: HTMLIFrameElement): void {
  const doc = iframe.contentDocument
  if (!doc || doc.head.querySelector(`link[href="${SKIN_HREF}"]`)) return
  const fonts = doc.createElement('style')
  fonts.textContent = [[400, plexSans400], [500, plexSans500]]
    .map(([w, url]) => `@font-face { font-family: "IBM Plex Sans"; font-weight: ${w}; font-display: swap; src: url("${url}") format("woff2"); }`)
    .join('\n')
  const link = doc.createElement('link')
  link.rel = 'stylesheet'
  link.href = SKIN_HREF
  doc.head.append(fonts, link)
}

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
