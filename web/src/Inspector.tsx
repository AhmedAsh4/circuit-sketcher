import type { ReactNode } from 'react'
import type { CheckResponse } from './checkLoop'
import { InspectorFooter } from './InspectorFooter'
import { IssueList } from './IssueList'
import type { Decision } from './opText'
import type { RunView } from './runState'
import { RunPanel } from './RunPanel'
import { Snapshot } from './Snapshot'

type Props = {
  view: RunView
  result: CheckResponse | null
  // A check request failed (not a problem in the drawing).
  error: string | null
  markedSvg: string | null
  // Fix it is offered: an error exists, no run is active, and the issue list is current.
  canFix: boolean
  bootFailed?: boolean
  fixDisabled?: boolean
  fixPrompt?: ReactNode
  onFix: () => void
  onDecision: (decision: Decision) => void
  previewNote: string | null
  proof: ReactNode
}

// The right-hand column: the check, the fix, the run and what it proved, in that order.
export function Inspector({
  view,
  result,
  error,
  markedSvg,
  canFix,
  bootFailed = false,
  fixDisabled = false,
  fixPrompt = null,
  onFix,
  onDecision,
  previewNote,
  proof,
}: Props) {
  return (
    <>
      <h2 className="visually-hidden">Inspector</h2>
      <section className="check" aria-label="Check">
        <h3>Check</h3>
        {error && <p role="alert">{error}</p>}
        {bootFailed && !result && !error && <p className="note">Reload the bench to run checks.</p>}
        {(result || (!error && !bootFailed)) && <IssueList result={result} />}
        {markedSvg && <Snapshot markedSvg={markedSvg} flagged={(result?.issues.length ?? 0) > 0} />}
      </section>
      {(canFix || fixPrompt || view.notice) && (
        <section className="fix-section" aria-label="Fix">
          <h3>Fix</h3>
          {canFix && <button type="button" className="fix" disabled={fixDisabled} onClick={onFix}>Fix it</button>}
          {fixPrompt}
          {view.notice && <p className="note">{view.notice}</p>}
        </section>
      )}
      <RunPanel view={view} onDecision={onDecision} previewNote={previewNote} proof={proof} />
      <InspectorFooter />
    </>
  )
}
