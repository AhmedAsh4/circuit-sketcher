// @vitest-environment happy-dom
import { act, createElement, useEffect } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { Sim } from './circuitjs'
import { NETWORK } from './errors'
import type { EditOp } from './opText'
import { previewXml } from './preview'
import { openStream, type SseEvent } from './runStream'
import { useRun } from './useRun'

vi.mock('./runStream', async (original) => ({ ...(await original<typeof import('./runStream')>()), openStream: vi.fn() }));

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

const addR: EditOp = { op: 'add_component', component: { id: 'R1', kind: 'resistor', pins: { a: 'n1', b: 'n2' }, params: { r: 360 } } }
const setR: EditOp = { op: 'set_param', component: 'R1', param: 'r', value: 470 }
const approval = (ops: EditOp[]): SseEvent => ({ event: 'approval', data: { proposal: { ops, reason: 'r' }, issues: [] } })
const canvas = (circuitjs: string): SseEvent => ({ event: 'canvas_update', data: { circuitjs } })

// A sim whose export is the last thing imported, as CircuitJS's is for a drawing it can round-trip.
function fakeSim(initial: string) {
  let drawn = initial
  const imports: string[] = []
  const sim = {
    exportCircuit: vi.fn(() => drawn),
    importCircuit: vi.fn(async (text: string) => { imports.push(text); drawn = text }),
  } as unknown as Sim
  return { sim, imports, drawn: () => drawn, edit: (text: string) => { drawn = text } }
}

type PreviewBody = { circuitjs: string; ops: EditOp[] }
let previews: PreviewBody[]
let previewReply: (body: PreviewBody) => Promise<Response>
const answer = (status: number, body: unknown) => new Response(JSON.stringify(body), { status })

// What the hook last returned; read after each act().
let hook: ReturnType<typeof useRun>
let host: HTMLDivElement
let root: Root

function Probe({ sim }: { sim: Sim }) {
  const current = useRun(sim)
  useEffect(() => { hook = current })
  return null
}

beforeEach(() => {
  previews = []
  previewReply = async (body) => answer(200, { circuitjs: `PREVIEW(${body.circuitjs}+${body.ops.map((o) => (o.op === 'add_component' ? o.component.id : o.op)).join(',')})` })
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    if (url === '/api/threads') return answer(200, { thread_id: 't1' })
    if (url === '/api/preview') {
      const body = JSON.parse(String(init?.body)) as PreviewBody
      previews.push(body)
      return previewReply(body)
    }
    throw new Error(`unexpected fetch ${url}`)
  }))
  host = document.createElement('div')
  document.body.append(host)
  root = createRoot(host)
})
afterEach(() => { act(() => root.unmount()); host.remove(); vi.unstubAllGlobals(); vi.mocked(openStream).mockReset() })

function streams(...runs: SseEvent[][]) {
  for (const events of runs) {
    vi.mocked(openStream).mockImplementationOnce(async function* () { for (const e of events) yield e })
  }
}
const settle = () => act(async () => { await new Promise((r) => setTimeout(r, 20)) })
function mount(sim: Sim) { act(() => root.render(createElement(Probe, { sim }))) }

it('previewXml posts the xml and the ops and returns the drawing', async () => {
  const xml = await previewXml('<cir/>', [addR])
  expect(xml).toBe('PREVIEW(<cir/>+R1)')
  expect(previews).toEqual([{ circuitjs: '<cir/>', ops: [addR] }])
})

it('previewXml throws the server reason on a failing op', async () => {
  previewReply = async () => answer(422, { detail: 'R1 does not exist.' })
  await expect(previewXml('<cir/>', [setR])).rejects.toThrow('R1 does not exist.')
})

it('an approval previews from the run xml, not from a fresh export', async () => {
  const s = fakeSim('EXPORT-AS-CIRCUITJS-RENUMBERED-IT')
  mount(s.sim)
  streams([approval([addR])])
  act(() => hook.startReplay('led_no_resistor', 'GALLERY-XML'))
  await settle()
  expect(previews).toEqual([{ circuitjs: 'GALLERY-XML', ops: [addR] }])
  expect(s.imports).toEqual(['PREVIEW(GALLERY-XML+R1)'])
  expect(hook.preview).toEqual({ mode: 'proposal', error: null })
})

it('a live run previews from the xml it posted', async () => {
  const s = fakeSim('POSTED')
  mount(s.sim)
  streams([approval([addR])])
  act(() => hook.startLive())
  await settle()
  expect(previews).toEqual([{ circuitjs: 'POSTED', ops: [addR] }])
})

it('Reject puts back exactly the drawing taken before the preview', async () => {
  const s = fakeSim('BEFORE')
  mount(s.sim)
  streams([approval([addR])], [])
  act(() => hook.startLive())
  await settle()
  expect(s.drawn()).toBe('PREVIEW(BEFORE+R1)')
  await act(async () => { hook.decide({ type: 'reject' }); await new Promise((r) => setTimeout(r, 20)) })
  expect(s.imports.at(-1)).toBe('BEFORE')
  expect(s.sim.exportCircuit()).toBe('BEFORE')
  expect(hook.preview.mode).toBe('none')
})

it('a canvas_update right behind the approval lands after the preview import', async () => {
  const s = fakeSim('BEFORE')
  mount(s.sim)
  let release!: () => void
  previewReply = async (body) => {
    await new Promise<void>((r) => { release = r })
    return answer(200, { circuitjs: `PREVIEW(${body.circuitjs})` })
  }
  streams([approval([addR]), canvas('SERVER-APPLIED')])
  act(() => hook.startReplay('x', 'GALLERY-XML'))
  await settle()
  expect(s.imports).toEqual([]) // the fetch is still out; the canvas_update waits behind it
  await act(async () => { release(); await new Promise((r) => setTimeout(r, 20)) })
  expect(s.imports).toEqual(['PREVIEW(GALLERY-XML)', 'SERVER-APPLIED'])
  expect(s.drawn()).toBe('SERVER-APPLIED')
  expect(hook.preview.mode).toBe('none')
})

it('a failing preview leaves the canvas alone and keeps the reason', async () => {
  const s = fakeSim('BEFORE')
  mount(s.sim)
  previewReply = async () => answer(422, { detail: 'R9 does not exist.' })
  streams([approval([setR])])
  act(() => hook.startReplay('x', 'GALLERY-XML'))
  await settle()
  expect(s.imports).toEqual([])
  expect(s.drawn()).toBe('BEFORE')
  expect(hook.preview).toEqual({ mode: 'none', error: 'R9 does not exist.' })
  expect(hook.view.approval).not.toBeNull() // the card still appears
})

it('the toggle swaps between the current drawing and the proposal', async () => {
  const s = fakeSim('BEFORE')
  mount(s.sim)
  streams([approval([addR])])
  act(() => hook.startLive())
  await settle()
  await act(async () => { await hook.togglePreview() })
  expect(s.drawn()).toBe('BEFORE')
  expect(hook.preview.mode).toBe('current')
  await act(async () => { await hook.togglePreview() })
  expect(s.drawn()).toBe('PREVIEW(BEFORE+R1)')
  expect(hook.preview.mode).toBe('proposal')
})

it('a second round previews from the same run xml with the approved ops before it', async () => {
  const s = fakeSim('POSTED')
  mount(s.sim)
  streams([approval([addR])], [canvas('APPLIED-1'), approval([setR])])
  act(() => hook.startLive())
  await settle()
  await act(async () => { hook.decide({ type: 'approve' }); await new Promise((r) => setTimeout(r, 30)) })
  expect(previews.map((p) => p.ops)).toEqual([[addR], [addR, setR]])
  expect(previews.map((p) => p.circuitjs)).toEqual(['POSTED', 'POSTED'])
})

it('a rejected round adds no ops to the next preview', async () => {
  const s = fakeSim('POSTED')
  mount(s.sim)
  streams([approval([addR])], [approval([setR])])
  act(() => hook.startLive())
  await settle()
  await act(async () => { hook.decide({ type: 'reject' }); await new Promise((r) => setTimeout(r, 30)) })
  expect(previews.map((p) => p.ops)).toEqual([[addR], [setR]])
})

it('an edit decision commits the edited ops', async () => {
  const s = fakeSim('POSTED')
  mount(s.sim)
  const edited: EditOp = { ...addR, component: { ...addR.component, params: { r: 1000 } } }
  streams([approval([addR])], [approval([setR])])
  act(() => hook.startLive())
  await settle()
  await act(async () => { hook.decide({ type: 'edit', ops: [edited] }); await new Promise((r) => setTimeout(r, 30)) })
  expect(previews.map((p) => p.ops)).toEqual([[addR], [edited, setR]])
})

it('a recorded reject decision puts the drawing back too', async () => {
  const s = fakeSim('BEFORE')
  mount(s.sim)
  streams([approval([addR]), { event: 'decision', data: { type: 'reject' } }])
  act(() => hook.startReplay('x', 'GALLERY-XML'))
  await settle()
  expect(s.imports).toEqual(['PREVIEW(GALLERY-XML+R1)', 'BEFORE'])
})

it('a preview that comes back after the run was reset is not imported', async () => {
  const s = fakeSim('BEFORE')
  mount(s.sim)
  let release!: () => void
  previewReply = async (body) => {
    await new Promise<void>((r) => { release = r })
    return answer(200, { circuitjs: `PREVIEW(${body.circuitjs})` })
  }
  streams([approval([addR])])
  act(() => hook.startReplay('x', 'GALLERY-XML'))
  await settle()
  act(() => hook.reset())
  await act(async () => { release(); await new Promise((r) => setTimeout(r, 20)) })
  expect(s.imports).toEqual([])
})

it('restores the drawing if an approve resume fails or ends without canvas_update', async () => {
  const s = fakeSim('BEFORE')
  mount(s.sim)
  streams([approval([addR])], [{ event: 'done', data: { outcome: 'The fix could not be applied.', edits: [] } }])
  act(() => hook.startLive())
  await settle()
  expect(s.drawn()).toBe('PREVIEW(BEFORE+R1)')
  await act(async () => { hook.decide({ type: 'approve' }); await new Promise((r) => setTimeout(r, 30)) })
  expect(s.drawn()).toBe('BEFORE')
  expect(hook.preview.mode).toBe('none')

  const s2 = fakeSim('BEFORE2')
  mount(s2.sim)
  streams([approval([addR])])
  vi.mocked(openStream).mockImplementationOnce(() => { throw new Error('HTTP 500') })
  act(() => hook.startLive())
  await settle()
  expect(s2.drawn()).toBe('PREVIEW(BEFORE2+R1)')
  await act(async () => { hook.decide({ type: 'approve' }); await new Promise((r) => setTimeout(r, 30)) })
  expect(s2.drawn()).toBe('BEFORE2')
  expect(hook.preview.mode).toBe('none')
})

it('previewXml maps network TypeError to NETWORK and hides 502 status codes', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('Failed to fetch') }))
  await expect(previewXml('<cir/>', [])).rejects.toThrow(NETWORK)

  vi.stubGlobal('fetch', vi.fn(async () => new Response('bad gateway', { status: 502 })))
  const msg = await previewXml('<cir/>', []).catch((e: unknown) => (e as Error).message)
  expect(msg).not.toMatch(/HTTP\s*5\d\d/i)
})
