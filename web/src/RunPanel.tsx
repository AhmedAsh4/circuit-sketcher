import type { ReactNode } from 'react'
import { ApprovalCard } from './ApprovalCard'
import type { Decision } from './opText'
import { isActive, type RunView } from './runState'
import { RunTimeline } from './RunTimeline'

type Props = {
  view: RunView
  onDecision: (decision: Decision) => void
  // Why the proposal is not drawn on the canvas, when the preview was refused.
  previewNote?: string | null
  // The proof, between the proposed fix and the explanation.
  proof?: ReactNode
}

// The server names the model with its provider ("google_genai:gemini-3.5-flash-lite"); the line says the model.
const modelName = (model: string) => model.slice(model.lastIndexOf(':') + 1)

export function RunPanel({ view, onDecision, previewNote = null, proof = null }: Props) {
  const { replay, steps, error, outcome, explanation, approval } = view
  if (!replay && steps.length === 0 && !error && !approval && !explanation && !outcome && !proof) return null
  return (
    <section className="run" aria-label="Agent run">
      <h3>Run</h3>
      {replay && (
        <p className="replay-line">{`${replay.label}, ${modelName(replay.model)}, ${replay.recordedAt.slice(0, 10)}`}</p>
      )}
      {(steps.length > 0 || isActive(view)) && (
        // Replays play back with shortened gaps, so their times would not be the recorded run's.
        <div aria-live="polite"><RunTimeline steps={steps} live={isActive(view)} showElapsed={replay === null} /></div>
      )}
      {error && <p role="alert" className="run-error">{error}</p>}
      {approval && (
        <ApprovalCard key={`${approval.round}:${JSON.stringify(approval.proposal.ops)}`}
          proposal={approval.proposal} onDecision={onDecision} previewNote={previewNote}
          readOnly={replay !== null || approval.decision !== null} decision={approval.decision} />
      )}
      {proof}
      {/* A run can end before explain (a drawing ingest cannot read); then the outcome is all there is. */}
      {(explanation || outcome) && (
        <>
          <h3>{explanation ? 'Explanation' : 'Outcome'}</h3>
          <p className="explanation">{explanation || outcome}</p>
        </>
      )}
    </section>
  )
}
