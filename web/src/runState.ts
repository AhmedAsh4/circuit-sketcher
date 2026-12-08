// What the run panel shows, as a pure reducer over the server's events.
import type { Decision, Proposal } from './opText'
import type { SseEvent } from './runStream'

// The fixed steps of a run, in the order the graph takes them.
export const STEP_LABELS = [
  'Read the drawing', 'Check', 'Propose a fix', 'Your approval', 'Apply', 'Simulate', 'Explain',
] as const
export type StepLabel = (typeof STEP_LABELS)[number]
export type StepState = 'waiting' | 'working' | 'done' | 'failed'
// Times are the browser's clock when the step's event arrived (performance.now() in useRun).
export type Step = { node: string; label: string; state: StepState; startedMs: number; endedMs: number | null; round: number }

// round counts the approvals in this run, so a new one is a new card even when the ops repeat.
export type Approval = { proposal: Proposal; decision: Decision | null; round: number }
export type RunView = {
  status: 'idle' | 'running' | 'awaiting' | 'done' | 'error'
  replay: { label: string; recordedAt: string; model: string } | null
  steps: Step[]
  error: string | null
  explanation: string
  approval: Approval | null
  notice: string | null
}

export type RunAction =
  | { type: 'started' }
  | { type: 'event'; event: SseEvent; at?: number }
  | { type: 'decided'; decision: Decision }
  | { type: 'ended'; at?: number }
  | { type: 'failed'; message: string; at?: number }
  | { type: 'notice'; text: string }
  | { type: 'reset' }

export const initialRun: RunView = {
  status: 'idle', replay: null, steps: [], error: null, explanation: '', approval: null, notice: null,
}

export const STOPPED = 'The run stopped before it finished.'
// The server sends a node event as each graph node reports; the step it names opens and the one before it closes.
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

// Closes the working step, if there is one, with the given state.
function closeStep(steps: Step[], state: 'done' | 'failed', at: number): Step[] {
  const last = steps.at(-1)
  if (last?.state !== 'working') return steps
  return [...steps.slice(0, -1), { ...last, state, endedMs: at }]
}

function openStep(steps: Step[], node: string, label: StepLabel, at: number): Step[] {
  const last = steps.at(-1)
  if (last?.label === label) return steps
  // A step earlier in the fixed order than the last one means the graph went round again.
  const round = !last ? 1 : order(label) < order(last.label) ? last.round + 1 : last.round
  return [...closeStep(steps, 'done', at), { node, label, state: 'working', startedMs: at, endedMs: null, round }]
}

const fail = (view: RunView, message: string, at: number): RunView =>
  ({ ...view, status: 'error', error: message, steps: closeStep(view.steps, 'failed', at) })

function onEvent(view: RunView, { event, data }: SseEvent, at: number): RunView {
  switch (event) {
    case 'replay':
      return { ...view, replay: { label: data.label, recordedAt: data.recorded_at, model: data.model } }
    case 'node': {
      const label = NODE_LABELS[data.name]
      return label ? { ...view, steps: openStep(view.steps, data.name, label, at) } : view
    }
    case 'token':
      return { ...view, explanation: view.explanation + data.text }
    case 'approval':
      // A replay carries on by itself, so only a live run stops to wait for the user.
      return {
        ...view,
        steps: openStep(view.steps, 'approve', 'Your approval', at),
        approval: { proposal: data.proposal, decision: null, round: (view.approval?.round ?? 0) + 1 },
        status: view.replay ? view.status : 'awaiting',
      }
    case 'decision':
      return view.approval ? { ...view, approval: { ...view.approval, decision: data } } : view
    case 'done':
      return { ...view, status: 'done', steps: closeStep(view.steps, 'done', at) }
    case 'error':
      return fail(view, data.detail, at)
    default:
      return view
  }
}

export function runReducer(view: RunView, action: RunAction): RunView {
  switch (action.type) {
    case 'started':
      return { ...initialRun, status: 'running' }
    case 'event':
      return onEvent(view, action.event, action.at ?? 0)
    case 'decided':
      return { ...view, status: 'running', approval: view.approval && { ...view.approval, decision: action.decision } }
    case 'ended':
      return view.status === 'running' ? fail(view, STOPPED, action.at ?? 0) : view
    case 'failed':
      return fail(view, action.message, action.at ?? 0)
    case 'notice':
      return { ...initialRun, notice: action.text }
    case 'reset':
      return initialRun
  }
}

export const isActive = (view: RunView): boolean => view.status === 'running' || view.status === 'awaiting'
