// What the run panel shows, as a pure reducer over the server's events.
import type { Decision, Proposal } from './opText'
import type { SseEvent } from './runStream'

export type LogLine = { kind: 'node' | 'done' | 'error'; text: string }
// round counts the approvals in this run, so a new one is a new card even when the ops repeat.
export type Approval = { proposal: Proposal; decision: Decision | null; round: number }
export type RunView = {
  status: 'idle' | 'running' | 'awaiting' | 'done' | 'error'
  replay: { label: string; recordedAt: string; model: string } | null
  log: LogLine[]
  explanation: string
  approval: Approval | null
  notice: string | null
}

export type RunAction =
  | { type: 'started' }
  | { type: 'event'; event: SseEvent }
  | { type: 'decided'; decision: Decision }
  | { type: 'ended' }
  | { type: 'failed'; message: string }
  | { type: 'notice'; text: string }
  | { type: 'reset' }

export const initialRun: RunView = { status: 'idle', replay: null, log: [], explanation: '', approval: null, notice: null }

export const STOPPED = 'The run stopped before it finished.'
const NODE_LABELS: Record<string, string> = {
  ingest: 'Reading the drawing',
  snapshot_user_edits: 'Reading the drawing',
  check: 'Checking',
  quickfix: 'Thinking about a fix',
  approve: 'Waiting for your approval',
  apply_edits: 'Applying the change',
  verify: 'Simulating',
  explain: 'Explaining',
}

const append = (log: LogLine[], line: LogLine): LogLine[] => [...log, line]

function onEvent(view: RunView, { event, data }: SseEvent): RunView {
  switch (event) {
    case 'replay':
      return { ...view, replay: { label: data.label, recordedAt: data.recorded_at, model: data.model } }
    case 'node': {
      const text = NODE_LABELS[data.name]
      const last = view.log.at(-1)
      if (!text || (last?.kind === 'node' && last.text === text)) return view
      return { ...view, log: append(view.log, { kind: 'node', text }) }
    }
    case 'token':
      return { ...view, explanation: view.explanation + data.text }
    case 'approval':
      // A replay carries on by itself, so only a live run stops to wait for the user.
      return { ...view, approval: { proposal: data.proposal, decision: null, round: (view.approval?.round ?? 0) + 1 }, status: view.replay ? view.status : 'awaiting' }
    case 'decision':
      return view.approval ? { ...view, approval: { ...view.approval, decision: data } } : view
    case 'done':
      return { ...view, status: 'done', log: append(view.log, { kind: 'done', text: data.outcome ?? 'Finished.' }) }
    case 'error':
      return { ...view, status: 'error', log: append(view.log, { kind: 'error', text: data.detail }) }
    default:
      return view
  }
}

export function runReducer(view: RunView, action: RunAction): RunView {
  switch (action.type) {
    case 'started':
      return { ...initialRun, status: 'running' }
    case 'event':
      return onEvent(view, action.event)
    case 'decided':
      return { ...view, status: 'running', approval: view.approval && { ...view.approval, decision: action.decision } }
    case 'ended':
      return view.status === 'running' ? runReducer(view, { type: 'failed', message: STOPPED }) : view
    case 'failed':
      return { ...view, status: 'error', log: append(view.log, { kind: 'error', text: action.message }) }
    case 'notice':
      return { ...initialRun, notice: action.text }
    case 'reset':
      return initialRun
  }
}

export const isActive = (view: RunView): boolean => view.status === 'running' || view.status === 'awaiting'
