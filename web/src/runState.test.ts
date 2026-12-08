import { expect, it } from 'vitest'
import { initialRun, runReducer, STOPPED, type RunView } from './runState'
import type { SseEvent } from './runStream'

// The run starts at 0 ms and event i arrives at (i + 1) * 1000 ms.
const start = (): RunView => runReducer(initialRun, { type: 'started', at: 0 })
function play(events: SseEvent[], from: RunView = start(), t0 = 0): RunView {
  return events.reduce((v, event, i) => runReducer(v, { type: 'event', event, at: t0 + (i + 1) * 1000 }), from)
}

const nodes = (...names: string[]): SseEvent[] => names.map((name) => ({ event: 'node', data: { name } }))
const approvalEvent: SseEvent = { event: 'approval', data: { proposal: { ops: [{ op: 'remove_component', component: 'R1' }], reason: 'because' }, issues: [] } }
const proposal = approvalEvent.data.proposal
const states = (v: RunView) => v.steps.map((s) => [s.label, s.state])

it('the first step is working as soon as the run starts', () => {
  expect(states(start())).toEqual([['Read the drawing', 'working']])
  expect(start().steps[0]).toMatchObject({ startedMs: 0, endedMs: null, round: 1 })
})

it('a node event finishes its own step and the next fixed step starts', () => {
  const v = play(nodes('ingest', 'check', 'quickfix'))
  expect(states(v)).toEqual([
    ['Read the drawing', 'done'], ['Check', 'done'], ['Propose a fix', 'done'], ['Your approval', 'working']])
  // each step lasts from the event before it (the run start for the first) to its own event
  expect(v.steps.map((s) => [s.startedMs, s.endedMs])).toEqual([[0, 1000], [1000, 2000], [2000, 3000], [3000, null]])
})

it('snapshot_user_edits extends Read the drawing instead of adding a step', () => {
  const v = play(nodes('ingest', 'snapshot_user_edits'))
  expect(states(v)).toEqual([['Read the drawing', 'done'], ['Check', 'working']])
  expect(v.steps[0]).toMatchObject({ startedMs: 0, endedMs: 2000 })
  expect(v.steps[1]).toMatchObject({ startedMs: 2000 })
})

it('maps the remaining nodes', () => {
  const v = play(nodes('ingest', 'check', 'quickfix', 'approve', 'apply_edits', 'verify', 'explain'))
  expect(v.steps.map((s) => s.label)).toEqual(
    ['Read the drawing', 'Check', 'Propose a fix', 'Your approval', 'Apply', 'Simulate', 'Explain'])
  expect(v.steps.every((s) => s.state === 'done')).toBe(true)
})

it('an approval event shows Your approval working, and the approve node finishes it', () => {
  const v = play([...nodes('ingest', 'check', 'quickfix'), approvalEvent])
  expect(v.steps.at(-1)).toMatchObject({ label: 'Your approval', state: 'working', startedMs: 3000 })
  expect(v.steps.filter((s) => s.label === 'Your approval')).toHaveLength(1)
  const after = play(nodes('approve'), v, 4000)
  expect(after.steps.find((s) => s.label === 'Your approval')).toMatchObject({ state: 'done', startedMs: 3000, endedMs: 5000 })
  expect(after.steps.at(-1)).toMatchObject({ label: 'Apply', state: 'working' })
})

it('a second quickfix after verify starts round 2', () => {
  const v = play(nodes('ingest', 'check', 'quickfix', 'approve', 'apply_edits', 'verify', 'quickfix'))
  // Explain was only expected after verify; the graph went round again instead, so it is not listed.
  expect(v.steps.filter((s) => s.label === 'Explain')).toHaveLength(0)
  expect(v.steps.at(-2)).toMatchObject({ label: 'Propose a fix', state: 'done', round: 2, startedMs: 6000, endedMs: 7000 })
  expect(v.steps.at(-1)).toMatchObject({ label: 'Your approval', state: 'working', round: 2 })
  expect(v.steps.find((s) => s.label === 'Simulate')).toMatchObject({ state: 'done', round: 1 })
})

it('error sets the working step to failed and keeps the detail', () => {
  const v = play([...nodes('ingest'), { event: 'error', data: { detail: 'Try again.' } }])
  expect(v.status).toBe('error')
  expect(v.error).toBe('Try again.')
  expect(v.steps.at(-1)).toMatchObject({ label: 'Check', state: 'failed', startedMs: 1000, endedMs: 2000 })
})

it('done drops the step that never ran and keeps the outcome', () => {
  // ingest can end the run itself (a drawing it cannot read): no Check ever runs.
  const v = play([...nodes('ingest'), { event: 'done', data: { outcome: 'x', edits: [] } }])
  expect(v.status).toBe('done')
  expect(states(v)).toEqual([['Read the drawing', 'done']])
  expect(v.outcome).toBe('x')
  expect(v.explanation).toBe('')
  expect(v.error).toBeNull()
})

it('appends tokens to the explanation', () => {
  expect(play([{ event: 'token', data: { text: 'Add ' } }, { event: 'token', data: { text: 'a resistor.' } }]).explanation)
    .toBe('Add a resistor.')
})

it('a live approval waits for the user', () => {
  const v = play([approvalEvent])
  expect(v.status).toBe('awaiting')
  expect(v.approval?.proposal).toEqual(proposal)
  expect(v.approval?.decision).toBeNull()
})

it('a replay keeps running through its approval and records the decision', () => {
  const v = play([
    { event: 'replay', data: { label: 'Replay of a real run', recorded_at: '2026-12-07', model: 'm' } },
    approvalEvent,
    { event: 'decision', data: { type: 'approve' } },
  ])
  expect(v.replay).toEqual({ label: 'Replay of a real run', recordedAt: '2026-12-07', model: 'm' })
  expect(v.status).toBe('running')
  expect(v.approval?.decision).toEqual({ type: 'approve' })
})

it('a live decision is recorded and the run goes on', () => {
  const awaiting = play([approvalEvent])
  const v = runReducer(awaiting, { type: 'decided', decision: { type: 'reject' } })
  expect(v.status).toBe('running')
  expect(v.approval?.decision).toEqual({ type: 'reject' })
})

it('a stream that ends while running is an error, but not while awaiting or done', () => {
  const stopped = runReducer(play(nodes('ingest')), { type: 'ended', at: 5000 })
  expect(stopped.status).toBe('error')
  expect(stopped.error).toBe(STOPPED)
  expect(stopped.steps.at(-1)).toMatchObject({ label: 'Check', state: 'failed', endedMs: 5000 })
  const awaiting = play([approvalEvent])
  expect(runReducer(awaiting, { type: 'ended', at: 9000 }).status).toBe('awaiting')
  const done = play([{ event: 'done', data: { outcome: 'x', edits: [] } }])
  expect(runReducer(done, { type: 'ended', at: 9000 }).status).toBe('done')
})

it('a failed request is an error with its message', () => {
  const v = runReducer(play(nodes('ingest')), { type: 'failed', message: 'HTTP 500', at: 3000 })
  expect(v).toMatchObject({ status: 'error', error: 'HTTP 500' })
  expect(v.steps.at(-1)!.state).toBe('failed')
})

it('a notice leaves the run idle', () => {
  const v = runReducer(start(), { type: 'notice', text: 'hello' })
  expect(v).toMatchObject({ status: 'idle', notice: 'hello', steps: [], error: null, outcome: null })
})

it('counts approval rounds within a run', () => {
  const v = play([approvalEvent, approvalEvent])
  expect(v.approval?.round).toBe(2)
  expect(runReducer(v, { type: 'started', at: 0 }).approval).toBeNull()
})
