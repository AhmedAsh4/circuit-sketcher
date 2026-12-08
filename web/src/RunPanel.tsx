import { ApprovalCard } from './ApprovalCard'
import type { Decision } from './opText'
import type { RunView } from './runState'

type Props = { view: RunView; onDecision: (decision: Decision) => void }

export function RunPanel({ view, onDecision }: Props) {
  const { replay, log, explanation, approval, notice } = view
  if (!replay && !notice && log.length === 0 && !approval) return null
  return (
    <section className="run" aria-label="Agent run">
      {replay && (
        <p className="badge">
          <strong>{replay.label}</strong>
          <span>{` (${replay.model}, ${replay.recordedAt.slice(0, 10)})`}</span>
        </p>
      )}
      {notice && <p className="note">{notice}</p>}
      <ol className="runlog" aria-live="polite">
        {log.map((line, i) => (
          <li key={i} className={line.kind}>{line.kind === 'done' ? <strong>{line.text}</strong> : line.text}</li>
        ))}
      </ol>
      {approval && (
        <ApprovalCard key={`${approval.round}:${JSON.stringify(approval.proposal.ops)}`}
          proposal={approval.proposal} onDecision={onDecision}
          readOnly={replay !== null || approval.decision !== null} decision={approval.decision} />
      )}
      {explanation && <p className="explanation">{explanation}</p>}
    </section>
  )
}
