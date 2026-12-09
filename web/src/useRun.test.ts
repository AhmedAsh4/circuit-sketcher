// @vitest-environment happy-dom
import { act, createElement, useEffect } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { Sim } from './circuitjs'
import type { EditOp } from './opText'
import { HttpError, openStream, type SseEvent } from './runStream'
import { useRun, type UseRunOptions } from './useRun'

vi.mock('./runStream', async (original) => ({ ...(await original<typeof import('./runStream')>()), openStream: vi.fn() }));

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

const addR: EditOp = { op: 'add_component', component: { id: 'R1', kind: 'resistor', pins: { a: 'n1', b: 'n2' }, params: { r: 360 } } }
const approval: SseEvent = { event: 'approval', data: { proposal: { ops: [addR], reason: 'r' }, issues: [] } }

function fakeSim(): Sim {
  return {
    exportCircuit: vi.fn(() => '<cir/>'),
    importCircuit: vi.fn(async () => {}),
    getCircuitAsSVG: vi.fn(),
    setSimRunning: vi.fn(),
  }
}

let hook: ReturnType<typeof useRun>
let host: HTMLDivElement
let root: Root

function Probe({ sim, opts }: { sim: Sim; opts: UseRunOptions }) {
  const current = useRun(sim, opts)
  useEffect(() => { hook = current })
  return null
}

beforeEach(() => {
  host = document.createElement('div')
  document.body.append(host)
  root = createRoot(host)
})

afterEach(() => {
  act(() => root.unmount())
  host.remove()
  vi.unstubAllGlobals()
  vi.mocked(openStream).mockReset()
})

const settle = () => act(async () => { await new Promise((r) => setTimeout(r, 20)) })

it('sends X-CSRF-Token on createThread, /runs, and /resume and calls onRunStarted', async () => {
  const fetchMock = vi.fn(async (url: string) => {
    if (url === '/api/threads') return new Response(JSON.stringify({ thread_id: 't1' }), { status: 200 })
    if (url === '/api/preview') return new Response(JSON.stringify({ circuitjs: '<cir/>' }), { status: 200 })
    throw new Error(`unexpected ${url}`)
  })
  vi.stubGlobal('fetch', fetchMock)
  vi.mocked(openStream)
    .mockImplementationOnce(async function* (_u, _b, _s, _h, onOpen) { onOpen?.(); yield approval })
    .mockImplementationOnce(async function* (_u, _b, _s, _h, onOpen) { onOpen?.(); yield { event: 'done', data: { outcome: 'Fixed.', edits: [] } } })

  const onRunStarted = vi.fn()
  act(() => root.render(createElement(Probe, { sim: fakeSim(), opts: { csrf: 'csrf-123', onRunStarted } })))
  act(() => hook.startLive())
  await settle()

  const threadInit = (fetchMock.mock.calls.find(([u]) => u === '/api/threads') as unknown as [string, RequestInit])[1]
  expect((threadInit.headers as Record<string, string>)['X-CSRF-Token']).toBe('csrf-123')
  expect(vi.mocked(openStream).mock.calls[0][3]).toEqual({ 'X-CSRF-Token': 'csrf-123' })
  expect(onRunStarted).toHaveBeenCalledTimes(1)

  await act(async () => { await hook.decide({ type: 'approve' }); await new Promise((r) => setTimeout(r, 20)) })
  expect(vi.mocked(openStream).mock.calls[1][3]).toEqual({ 'X-CSRF-Token': 'csrf-123' })
  expect(onRunStarted).toHaveBeenCalledTimes(1)
})

it('calls onHttpError on 429 and 401 before marking the run failed', async () => {
  const onHttpError = vi.fn()
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ thread_id: 't1' }), { status: 200 })))
  vi.mocked(openStream).mockImplementationOnce(() => {
    throw new HttpError('Daily limit hit.', 429)
  })
  act(() => root.render(createElement(Probe, { sim: fakeSim(), opts: { csrf: 'c', onHttpError } })))
  act(() => hook.startLive())
  await settle()
  expect(onHttpError).toHaveBeenCalledWith(429, 'Daily limit hit.')
  expect(hook.view.status).toBe('error')

  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ detail: 'Sign in.' }), { status: 401 })))
  act(() => hook.startLive())
  await settle()
  expect(onHttpError).toHaveBeenCalledWith(401, 'Sign in.')
  expect(hook.view.status).toBe('error')
})

it('calls onNoReplay and resets to idle on replay 404', async () => {
  const onNoReplay = vi.fn()
  vi.mocked(openStream).mockImplementationOnce(() => {
    throw new HttpError('No such replay.', 404)
  })
  act(() => root.render(createElement(Probe, { sim: fakeSim(), opts: { onNoReplay } })))
  act(() => hook.startReplay('missing', '<cir/>'))
  await settle()
  expect(onNoReplay).toHaveBeenCalledTimes(1)
  expect(hook.view.status).toBe('idle')
})
