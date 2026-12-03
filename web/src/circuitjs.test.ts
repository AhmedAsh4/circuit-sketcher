import { describe, expect, it } from 'vitest'
import { snapshotSvg, waitForSim, type Sim } from './circuitjs'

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
