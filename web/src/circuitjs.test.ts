// @vitest-environment happy-dom
// @vitest-environment-options { "settings": { "handleDisabledFileLoadingAsSuccess": true } }
import { describe, expect, it } from 'vitest'
import { circuitjsUrl, skinCircuitJS, snapshotSvg, waitForSim, type Sim } from './circuitjs'
import { CJS_COLORS } from './tokens'

function fakeSim(): Sim {
  return {
    exportCircuit: () => '<cir/>',
    importCircuit: async () => {},
    getCircuitAsSVG() {
      setTimeout(() => this.onsvgrendered?.(this, '<svg>drawn</svg>'), 10)
    },
    setSimRunning: () => {},
  }
}

function fakeIframe(win: Record<string, unknown>): HTMLIFrameElement {
  return { contentWindow: win } as unknown as HTMLIFrameElement
}

describe('waitForSim', () => {
  it('resolves once CircuitJS1 appears', async () => {
    const win: Record<string, unknown> = {}
    const sim = fakeSim()
    setTimeout(() => { win.CircuitJS1 = sim }, 50)
    await expect(waitForSim(fakeIframe(win))).resolves.toBe(sim)
  })

  it('resolves through the oncircuitjsloaded hook', async () => {
    const win: Record<string, unknown> = {}
    const sim = fakeSim()
    const waiting = waitForSim(fakeIframe(win))
    setTimeout(() => (win.oncircuitjsloaded as (s: Sim) => void)(sim), 20)
    await expect(waiting).resolves.toBe(sim)
  })

  it('rejects when CircuitJS never loads', async () => {
    await expect(waitForSim(fakeIframe({}), 100)).rejects.toThrow('CircuitJS did not load')
  })
})

describe('snapshotSvg', () => {
  it('resolves with the rendered SVG', async () => {
    await expect(snapshotSvg(fakeSim())).resolves.toBe('<svg>drawn</svg>')
  })

  it('rejects when nothing renders', async () => {
    const sim = { ...fakeSim(), getCircuitAsSVG: () => {} }
    await expect(snapshotSvg(sim, 50)).rejects.toThrow('no SVG')
  })
})

describe('circuitjsUrl', () => {
  const params = new URL(circuitjsUrl('circuitjs.html'), 'http://x').searchParams

  it('puts the sheet behind the drawing and drops the CircuitJS sidebar', () => {
    expect(params.get('whiteBackground')).toBe('true')
    expect(params.get('hideSidebar')).toBe('true')
    expect(params.get('cct')).toBe('')
  })

  // CircuitJS reads only #rrggbb; anything else draws every wire black instead of falling back.
  it('passes every colour as #rrggbb', () => {
    for (const name of ['neutralColor', 'positiveColor', 'negativeColor', 'selectColor', 'currentColor'] as const) {
      expect(params.get(name)).toMatch(/^#[0-9a-f]{6}$/)
      expect(params.get(name)).toBe(CJS_COLORS[name])
    }
  })
})

describe('skinCircuitJS', () => {
  function frameWithDoc(): { iframe: HTMLIFrameElement; doc: Document } {
    const doc = document.implementation.createHTMLDocument('cjs')
    return { iframe: { contentDocument: doc } as unknown as HTMLIFrameElement, doc }
  }

  it('links the skin stylesheet once, however often it is called', () => {
    const { iframe, doc } = frameWithDoc()
    skinCircuitJS(iframe)
    skinCircuitJS(iframe)
    const links = doc.head.querySelectorAll('link[rel="stylesheet"]')
    expect(links).toHaveLength(1)
    expect(links[0].getAttribute('href')).toBe('/circuitjs-skin.css')
  })

  it('does nothing without a document', () => {
    expect(() => skinCircuitJS({ contentDocument: null } as unknown as HTMLIFrameElement)).not.toThrow()
  })
})
