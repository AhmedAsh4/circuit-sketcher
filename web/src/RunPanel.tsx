import { ApprovalCard } from './ApprovalCard'
import type { Decision } from './opText'
import { isActive, type RunView } from './runState'
import { RunTimeline } from './RunTimeline'

type Props = { view: RunView; onDecision: (decision: Decision) => void }

export function RunPanel({ view, onDecision }: Props) {
  const { replay, steps, error, outcome, explanation, approval, notice } = view
  if (!replay && !notice && steps.length === 0 && !error && !approval && !explanation && !outcome) return null
  return (
    <section className="run" aria-label="Agent run">
      {replay && (
        <p className="replay-line">{`${replay.label}, ${replay.model}, ${replay.recordedAt.slice(0, 10)}`}</p>
      )}
      {notice && <p className="note">{notice}</p>}
      {(steps.length > 0 || isActive(view)) && (
        // Replays play back with shortened gaps, so their times would not be the recorded run's.
        <div aria-live="polite"><RunTimeline steps={steps} live={isActive(view)} showElapsed={replay === null} /></div>
      )}
      {error && <p role="alert" className="run-error">{error}</p>}
      {approval && (
        <ApprovalCard key={`${approval.round}:${JSON.stringify(approval.proposal.ops)}`}
          proposal={approval.proposal} onDecision={onDecision}
          readOnly={replay !== null || approval.decision !== null} decision={approval.decision} />
      )}
      {/* A run can end before explain (a drawing ingest cannot read); then the outcome is all there is. */}
      {(explanation || outcome) && <p className="explanation">{explanation || outcome}</p>}
    </section>
  )
}
