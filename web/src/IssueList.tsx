import type { CheckResponse } from './checkLoop'

type Props = { result: CheckResponse }

export function IssueList({ result }: Props) {
  const simOff = !result.sim.ok && result.circuit.components.length > 0
  return (
    <>
      {simOff && <p className="note">Simulation unavailable, showing drawing checks only.</p>}
      <ul aria-live="polite" className="issues">
        {result.issues.length === 0
          ? <li className="ok">No problems found.</li>
          : result.issues.map((issue, i) => (
            <li key={`${issue.code}-${i}`} className={issue.severity}>{issue.message}</li>
          ))}
      </ul>
    </>
  )
}
