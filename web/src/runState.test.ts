import { expect, it } from 'vitest'
import { initialRun, runReducer, STOPPED, type RunView } from './runState'
import type { SseEvent } from './runStream'

function play(events: SseEvent[], from: RunView = runReducer(initialRun, { type: 'started' })): RunView {
  return events.reduce((v, event, i) => runReducer(v, { type: 'event', event, at: (i + 1) * 1000 }), from)
}

const nodes = (...names: string[]): SseEvent[] => names.map((name) => ({ event: 'node', data: { name } }))
const proposal = { ops: [{ op: 'remove_component', component: 'R1' }], reason: 'because' }

it('node events become steps, the last one working, and repeats merge', () => {
  const v = play(nodes('ingest', 'snapshot_user_edits', 'check', 'quickfix'))
  expect(v.steps.map((s) => [s.label, s.state])).toEqual(
    [['Read the drawing', 'done'], ['Check', 'done'], ['Propose a fix', 'working']])
  expect(v.steps[0]).toMatchObject({ node: 'ingest', startedMs: 1000, endedMs: 3000, round: 1 })
  expect(v.steps[2]).toMatchObject({ startedMs: 4000, endedMs: null })
})

it('maps the remaining nodes', () => {
  const v = play(nodes('apply_edits', 'verify', 'explain'))
  expect(v.steps.map((s) => s.label)).toEqual(['Apply', 'Simulate', 'Explain'])
})

it('an approval marks Your approval as working, and the approve node merges into it', () => {
  const v = play([...nodes('ingest', 'check', 'quickfix'), { event: 'approval', data: { proposal, issues: [] } }])
  expect(v.steps.at(-1)).toMatchObject({ label: 'Your approval', state: 'working' })
  expect(v.steps.at(-2)).toMatchObject({ label: 'Propose a fix', state: 'done' })
  const after = play(nodes('approve'), v)
  expect(after.steps.filter((s) => s.label === 'Your approval')).toHaveLength(1)
})

it('a second quickfix after verify starts round 2', () => {
  const v = play(nodes('ingest', 'check', 'quickfix', 'approve', 'apply_edits', 'verify', 'quickfix'))
  expect(v.steps.at(-1)).toMatchObject({ label: 'Propose a fix', state: 'working', round: 2 })
  expect(v.steps.at(-2)).toMatchObject({ label: 'Simulate', state: 'done', round: 1 })
})

it('error sets the working step to failed and keeps the detail', () => {
  const v = play([...nodes('ingest', 'check'), { event: 'error', data: { detail: 'Try again.' } }])
  expect(v.status).toBe('error')
  expect(v.error).toBe('Try again.')
  expect(v.steps.at(-1)).toMatchObject({ label: 'Check', state: 'failed', endedMs: 3000 })
})

it('done closes the working step and finishes', () => {
  const v = play([...nodes('explain'), { event: 'done', data: { outcome: 'Fixed and checked by simulation.', edits: [] } }])
  expect(v.status).toBe('done')
  expect(v.steps.at(-1)).toMatchObject({ label: 'Explain', state: 'done', endedMs: 2000 })
  expect(v.error).toBeNull()
})

it('appends tokens to the explanation', () => {
  expect(play([{ event: 'token', data: { text: 'Add ' } }, { event: 'token', data: { text: 'a resistor.' } }]).explanation)
    .toBe('Add a resistor.')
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
  const stopped = runReducer(play(nodes('ingest')), { type: 'ended', at: 5000 })
  expect(stopped.status).toBe('error')
  expect(stopped.error).toBe(STOPPED)
  expect(stopped.steps[0]).toMatchObject({ state: 'failed', endedMs: 5000 })
  const awaiting = play([{ event: 'approval', data: { proposal, issues: [] } }])
  expect(runReducer(awaiting, { type: 'ended' }).status).toBe('awaiting')
  const done = play([{ event: 'done', data: { outcome: 'x', edits: [] } }])
  expect(runReducer(done, { type: 'ended' }).status).toBe('done')
})

it('a failed request is an error with its message', () => {
  const v = runReducer(play(nodes('ingest')), { type: 'failed', message: 'HTTP 500' })
  expect(v).toMatchObject({ status: 'error', error: 'HTTP 500' })
  expect(v.steps[0].state).toBe('failed')
})

it('a notice leaves the run idle', () => {
  const v = runReducer(runReducer(initialRun, { type: 'started' }), { type: 'notice', text: 'hello' })
  expect(v).toMatchObject({ status: 'idle', notice: 'hello', steps: [], error: null })
})

it('counts approval rounds within a run', () => {
  const event = { event: 'approval', data: { proposal, issues: [] } } as const
  const v = play([event, event])
  expect(v.approval?.round).toBe(2)
  expect(runReducer(v, { type: 'started' }).approval).toBeNull()
})
