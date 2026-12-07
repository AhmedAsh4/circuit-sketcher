import { expect, it } from 'vitest'
import { initialRun, runReducer, type RunView } from './runState'
import type { SseEvent } from './runStream'

function play(events: SseEvent[], from: RunView = runReducer(initialRun, { type: 'started' })): RunView {
  return events.reduce((v, event) => runReducer(v, { type: 'event', event }), from)
}

const proposal = { ops: [{ op: 'remove_component', component: 'R1' }], reason: 'because' }

it('logs one friendly line per node and merges repeats', () => {
  const v = play([
    { event: 'node', data: { name: 'ingest' } },
    { event: 'node', data: { name: 'snapshot_user_edits' } },
    { event: 'node', data: { name: 'check' } },
    { event: 'node', data: { name: 'quickfix' } },
  ])
  expect(v.log.map((l) => l.text)).toEqual(['Reading the drawing', 'Checking', 'Thinking about a fix'])
})

it('maps the remaining nodes', () => {
  const v = play(['approve', 'apply_edits', 'verify', 'explain'].map((name) => ({ event: 'node', data: { name } })))
  expect(v.log.map((l) => l.text)).toEqual(
    ['Waiting for your approval', 'Applying the change', 'Simulating', 'Explaining'])
})

it('appends tokens to the explanation', () => {
  expect(play([{ event: 'token', data: { text: 'Add ' } }, { event: 'token', data: { text: 'a resistor.' } }]).explanation)
    .toBe('Add a resistor.')
})

it('shows the outcome as a bold log line and finishes', () => {
  const v = play([{ event: 'done', data: { outcome: 'Fixed and checked by simulation.', edits: [] } }])
  expect(v.status).toBe('done')
  expect(v.log.at(-1)).toEqual({ kind: 'done', text: 'Fixed and checked by simulation.' })
})

it('shows the error detail', () => {
  const v = play([{ event: 'error', data: { detail: 'Try again.' } }])
  expect(v.status).toBe('error')
  expect(v.log.at(-1)).toEqual({ kind: 'error', text: 'Try again.' })
})

it('a live approval waits for the user', () => {
  const v = play([{ event: 'approval', data: { proposal, issues: [] } }])
  expect(v.status).toBe('awaiting')
  expect(v.approval?.proposal).toEqual(proposal)
  expect(v.approval?.decision).toBeNull()
})

it('a replay keeps running through its approval and records the decision', () => {
  const v = play([
    { event: 'replay', data: { label: 'Replay of a real run', recorded_at: '2026-12-07', model: 'm' } },
    { event: 'approval', data: { proposal, issues: [] } },
    { event: 'decision', data: { type: 'approve' } },
  ])
  expect(v.replay).toEqual({ label: 'Replay of a real run', recordedAt: '2026-12-07', model: 'm' })
  expect(v.status).toBe('running')
  expect(v.approval?.decision).toEqual({ type: 'approve' })
})

it('a live decision is recorded and the run goes on', () => {
  const awaiting = play([{ event: 'approval', data: { proposal, issues: [] } }])
  const v = runReducer(awaiting, { type: 'decided', decision: { type: 'reject' } })
  expect(v.status).toBe('running')
  expect(v.approval?.decision).toEqual({ type: 'reject' })
})

it('a stream that ends while running is an error, but not while awaiting or done', () => {
  expect(runReducer(runReducer(initialRun, { type: 'started' }), { type: 'ended' }).status).toBe('error')
  const awaiting = play([{ event: 'approval', data: { proposal, issues: [] } }])
  expect(runReducer(awaiting, { type: 'ended' }).status).toBe('awaiting')
  const done = play([{ event: 'done', data: { outcome: 'x', edits: [] } }])
  expect(runReducer(done, { type: 'ended' }).status).toBe('done')
})

it('a notice leaves the run idle', () => {
  const v = runReducer(runReducer(initialRun, { type: 'started' }), { type: 'notice', text: 'hello' })
  expect(v).toMatchObject({ status: 'idle', notice: 'hello' })
})

it('counts approval rounds within a run', () => {
  const event = { event: 'approval', data: { proposal, issues: [] } } as const
  const v = play([event, event])
  expect(v.approval?.round).toBe(2)
  expect(runReducer(v, { type: 'started' }).approval).toBeNull()
})
