import { useState } from 'react'
import { describeParts, numberField, opValueText, withNumber, type Decision, type EditOp, type Proposal } from './opText'

type Props = {
  proposal: Proposal
  onDecision: (decision: Decision) => void
  readOnly?: boolean
  decision?: Decision | null
  // Why the proposal could not be drawn on the canvas, when the preview was refused.
  previewNote?: string | null
}

const DECISION_WORDS = { approve: 'approved', reject: 'rejected', edit: 'approved with changed values' } as const

// The text of each number field, by op index; a missing key means the user has not touched it.
type Drafts = Record<number, string>

function draftOps(ops: EditOp[], drafts: Drafts): EditOp[] {
  return ops.map((op, i) => (drafts[i] === undefined ? op : withNumber(op, Number(drafts[i]))))
}

function valid(ops: EditOp[], drafts: Drafts): boolean {
  const touched = Object.keys(drafts).map(Number)
  return touched.length > 0 && touched.every((i) => {
    const field = numberField(ops[i])
    const n = drafts[i].trim() === '' ? NaN : Number(drafts[i])
    return field !== null && Number.isFinite(n) && (!field.positive || n > 0)
  })
}

export function ApprovalCard({ proposal, onDecision, readOnly = false, decision = null, previewNote = null }: Props) {
  const [drafts, setDrafts] = useState<Drafts>({})
  return (
    <section className="approval" aria-label="Proposed fix">
      <h3>Proposed fix</h3>
      {proposal.reason && <p className="reason">{proposal.reason}</p>}
      {previewNote && <p className="note">{`Not shown on the drawing: ${previewNote}`}</p>}
      <table className="ops">
        <thead>
          <tr><th scope="col">Change</th><th scope="col">Part</th><th scope="col">Detail</th><th scope="col">Value</th></tr>
        </thead>
        <tbody>
          {proposal.ops.map((op, i) => {
            const { change, part, detail } = describeParts(op)
            const field = readOnly ? null : numberField(op)
            return (
              <tr key={i}>
                <td>{change}</td>
                <td className="num">{part}</td>
                <td>{detail}</td>
                <td className="op-value">
                  {field ? (
                    <>
                      <input type="number" step="any" className="num" value={drafts[i] ?? String(field.value)}
                        aria-label={`Value for ${field.label}${field.unit ? ` (${field.unit})` : ''}`}
                        onChange={(e) => setDrafts({ ...drafts, [i]: e.target.value })} />
                      {field.unit && <span className="unit">{field.unit}</span>}
                    </>
                  ) : <span className="num">{opValueText(op)}</span>}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
      {readOnly ? (
        decision && <p className="decision">{`Decision: ${DECISION_WORDS[decision.type]}`}</p>
      ) : (
        <div className="buttons">
          <button type="button" className="primary" onClick={() => onDecision({ type: 'approve' })}>Approve</button>
          <button type="button" disabled={!valid(proposal.ops, drafts)}
            onClick={() => onDecision({ type: 'edit', ops: draftOps(proposal.ops, drafts) })}>
            Approve with my values
          </button>
          <button type="button" className="text" onClick={() => onDecision({ type: 'reject' })}>Reject</button>
        </div>
      )}
    </section>
  )
}
