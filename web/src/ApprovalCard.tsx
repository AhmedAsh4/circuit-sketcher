import { useId, useState } from 'react'
import { describeParts, numberField, opValueText, withNumber, type Decision, type EditOp, type NumberField, type Proposal } from './opText'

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

function fieldError(field: NumberField | null, raw: string | undefined): string | null {
  if (raw === undefined) return null
  if (field === null) return 'Enter a valid number.'
  const trimmed = raw.trim()
  if (trimmed === '') return 'Enter a valid number.'
  const n = Number(trimmed)
  if (!Number.isFinite(n)) return 'Enter a valid number.'
  if (field.positive && n <= 0) return 'Enter a positive number.'
  return null
}

function valid(ops: EditOp[], drafts: Drafts): boolean {
  const touched = Object.keys(drafts).map(Number)
  return touched.length > 0 && touched.every((i) => fieldError(numberField(ops[i]), drafts[i]) === null)
}

export function ApprovalCard({ proposal, onDecision, readOnly = false, decision = null, previewNote = null }: Props) {
  const baseId = useId()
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
            const err = field ? fieldError(field, drafts[i]) : null
            const errId = `${baseId}-err-${i}`
            return (
              <tr key={i}>
                <td>{change}</td>
                <td className="num">{part}</td>
                <td>{detail}</td>
                <td className="op-value">
                  {field ? (
                    <>
                      <div className="op-field">
                        <input
                          type="number"
                          step="any"
                          className="num"
                          value={drafts[i] ?? String(field.value)}
                          aria-label={`Value for ${field.label}${field.unit ? ` (${field.unit})` : ''}`}
                          aria-invalid={err ? 'true' : undefined}
                          aria-describedby={err ? errId : undefined}
                          onChange={(e) => setDrafts({ ...drafts, [i]: e.target.value })}
                        />
                        {field.unit && <span className="unit">{field.unit}</span>}
                      </div>
                      {err && <span id={errId} className="op-error">{err}</span>}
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
