import { useState } from 'react'
import { describeOp, numberField, withNumber, type Decision, type EditOp, type Proposal } from './opText'

type Props = {
  proposal: Proposal
  onDecision: (decision: Decision) => void
  readOnly?: boolean
  decision?: Decision | null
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

export function ApprovalCard({ proposal, onDecision, readOnly = false, decision = null }: Props) {
  const [drafts, setDrafts] = useState<Drafts>({})
  return (
    <section className="approval" aria-label="Proposed fix">
      <h2>Proposed fix</h2>
      {proposal.reason && <p>{proposal.reason}</p>}
      <ul>
        {proposal.ops.map((op, i) => {
          const field = readOnly ? null : numberField(op)
          return (
            <li key={i}>
              {describeOp(op)}
              {field && (
                <label className="value">
                  {`Value for ${field.label}${field.unit ? ` (${field.unit})` : ''}`}
                  <input type="number" step="any" value={drafts[i] ?? String(field.value)}
                    onChange={(e) => setDrafts({ ...drafts, [i]: e.target.value })} />
                </label>
              )}
            </li>
          )
        })}
      </ul>
      {readOnly ? (
        decision && <p className="decision">{`Decision: ${DECISION_WORDS[decision.type]}`}</p>
      ) : (
        <div className="buttons">
          <button type="button" onClick={() => onDecision({ type: 'approve' })}>Approve</button>
          <button type="button" disabled={!valid(proposal.ops, drafts)}
            onClick={() => onDecision({ type: 'edit', ops: draftOps(proposal.ops, drafts) })}>
            Approve with my values
          </button>
          <button type="button" onClick={() => onDecision({ type: 'reject' })}>Reject</button>
        </div>
      )}
    </section>
  )
}
