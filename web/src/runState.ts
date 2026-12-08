// What the run panel shows, as a pure reducer over the server's events.
import type { Decision, Proposal } from './opText'
import type { SseEvent } from './runStream'

// The fixed steps of a run, in the order the graph takes them.
export const STEP_LABELS = [
  'Read the drawing', 'Check', 'Propose a fix', 'Your approval', 'Apply', 'Simulate', 'Explain',
] as const
export type StepLabel = (typeof STEP_LABELS)[number]
export type StepState = 'waiting' | 'working' | 'done' | 'failed'
// Times are the browser's clock (performance.now() in useRun). A step runs from the event before
// it (the run's start for the first) to its own node event.
export type Step = { node: string; label: string; state: StepState; startedMs: number; endedMs: number | null; round: number }

// round counts the approvals in this run, so a new one is a new card even when the ops repeat.
export type Approval = { proposal: Proposal; decision: Decision | null; round: number }
export type RunView = {
  status: 'idle' | 'running' | 'awaiting' | 'done' | 'error'
  replay: { label: string; recordedAt: string; model: string } | null
  steps: Step[]
  error: string | null
  outcome: string | null
  explanation: string
  approval: Approval | null
  notice: string | null
}

export type RunAction =
  | { type: 'started'; at: number }
  | { type: 'event'; event: SseEvent; at: number }
  | { type: 'decided'; decision: Decision }
  | { type: 'ended'; at: number }
  | { type: 'failed'; message: string; at: number }
  | { type: 'notice'; text: string }
  | { type: 'reset' }

export const initialRun: RunView = {
  status: 'idle', replay: null, steps: [], error: null, outcome: null, explanation: '', approval: null, notice: null,
}

export const STOPPED = 'The run stopped before it finished.'
// The server sends a node event when that node has finished (LangGraph `updates`, api/sse.py).
const NODE_LABELS: Record<string, StepLabel> = {
  ingest: 'Read the drawing',
  snapshot_user_edits: 'Read the drawing',
  check: 'Check',
  quickfix: 'Propose a fix',
  approve: 'Your approval',
  apply_edits: 'Apply',
  verify: 'Simulate',
  explain: 'Explain',
}

const order = (label: string) => STEP_LABELS.indexOf(label as StepLabel)
const nodeOf = (label: StepLabel) => Object.keys(NODE_LABELS).find((n) => NODE_LABELS[n] === label)!
const working = (label: StepLabel, startedMs: number, round: number): Step =>
  ({ node: nodeOf(label), label, state: 'working', startedMs, endedMs: null, round })

// A working step is only what the graph is expected to do next, until its own event arrives.
function closeStep(steps: Step[], state: 'done' | 'failed', at: number): Step[] {
  const last = steps.at(-1)
  if (last?.state !== 'working') return steps
  return [...steps.slice(0, -1), { ...last, state, endedMs: at }]
}

const dropExpected = (steps: Step[]): Step[] => (steps.at(-1)?.state === 'working' ? steps.slice(0, -1) : steps)

// Makes label the working step. An expected step that did not come is dropped, and its start passes on.
function expectStep(steps: Step[], label: StepLabel, at: number): Step[] {
  const last = steps.at(-1)
  if (last?.label === label && last.state === 'working') return steps
  const from = last?.state === 'working' ? last.startedMs : (last?.endedMs ?? at)
  const kept = dropExpected(steps)
  const prev = kept.at(-1)
  // A step no later in the fixed order than the one before it means the graph went round again.
  const round = !prev ? 1 : order(label) <= order(prev.label) ? prev.round + 1 : prev.round
  return [...kept, working(label, from, round)]
}

// A node finished: its step is done now, and the next fixed step is expected.
function finishStep(steps: Step[], node: string, label: StepLabel, at: number): Step[] {
  const kept = dropExpected(steps)
  const last = kept.at(-1)
  let done: Step[]
  if (last?.label === label && last.state === 'done') {
    done = [...kept.slice(0, -1), { ...last, endedMs: at }] // snapshot_user_edits after ingest
  } else {
    const closed = closeStep(expectStep(steps, label, at), 'done', at)
    done = [...closed.slice(0, -1), { ...closed.at(-1)!, node }]
  }
  const next = STEP_LABELS[order(label) + 1]
  return next ? [...done, working(next, at, done.at(-1)!.round)] : done
}

const fail = (view: RunView, message: string, at: number): RunView =>
  ({ ...view, status: 'error', error: message, steps: closeStep(view.steps, 'failed', at) })

function onEvent(view: RunView, { event, data }: SseEvent, at: number): RunView {
  switch (event) {
    case 'replay':
      return { ...view, replay: { label: data.label, recordedAt: data.recorded_at, model: data.model } }
    case 'node': {
      const label = NODE_LABELS[data.name]
      return label ? { ...view, steps: finishStep(view.steps, data.name, label, at) } : view
    }
    case 'token':
      return { ...view, explanation: view.explanation + data.text }
    case 'approval':
      // A replay carries on by itself, so only a live run stops to wait for the user.
      return {
        ...view,
        steps: expectStep(view.steps, 'Your approval', at),
        approval: { proposal: data.proposal, decision: null, round: (view.approval?.round ?? 0) + 1 },
        status: view.replay ? view.status : 'awaiting',
      }
    case 'decision':
      return view.approval ? { ...view, approval: { ...view.approval, decision: data } } : view
    case 'done':
      // Every node has reported by now, so a step still expected never ran.
      return { ...view, status: 'done', outcome: data.outcome ?? null, steps: dropExpected(view.steps) }
    case 'error':
      return fail(view, data.detail, at)
    default:
      return view
  }
}

export function runReducer(view: RunView, action: RunAction): RunView {
  switch (action.type) {
    case 'started':
      return { ...initialRun, status: 'running', steps: [working('Read the drawing', action.at, 1)] }
    case 'event':
      return onEvent(view, action.event, action.at)
    case 'decided':
      return { ...view, status: 'running', approval: view.approval && { ...view.approval, decision: action.decision } }
    case 'ended':
      return view.status === 'running' ? fail(view, STOPPED, action.at) : view
    case 'failed':
      return fail(view, action.message, action.at)
    case 'notice':
      return { ...initialRun, notice: action.text }
    case 'reset':
      return initialRun
  }
}

export const isActive = (view: RunView): boolean => view.status === 'running' || view.status === 'awaiting'
