import type { CheckResponse } from './checkLoop'

type Props = { result: CheckResponse | null }

const EMPTY_DRAWING = 'Draw a part or load an example. Checks run as you edit.'
const SKELETON_ROWS = 3
const SEVERITY_WORDS = { error: 'Error', warning: 'Warning' } as const

// Issue rows in a keylined register: severity word, the message, the parts it names.
export function IssueList({ result }: Props) {
  if (!result) {
    return (
      <ul className="issues is-loading" aria-busy="true" aria-label="Checking the drawing">
        {Array.from({ length: SKELETON_ROWS }, (_, i) => (
          <li key={i} className="issue is-skeleton" aria-hidden="true"><span className="bar" /><span className="bar is-long" /></li>
        ))}
      </ul>
    )
  }
  const drawn = result.circuit.components.length > 0
  const simOff = !result.sim.ok && drawn
  return (
    <>
      {simOff && <p className="note">Simulation unavailable, showing drawing checks only.</p>}
      <ul aria-live="polite" className="issues">
        {!drawn ? <li className="issue empty">{EMPTY_DRAWING}</li>
          : result.issues.length === 0 ? <li className="issue ok">No problems found.</li>
          : result.issues.map((issue, i) => (
            <li key={`${issue.code}-${i}`} className={`issue ${issue.severity}`}>
              <span className="severity">{SEVERITY_WORDS[issue.severity]}</span>
              <span className="message">{issue.message}</span>
              {issue.components.length > 0 && <span className="parts num">{issue.components.join(' ')}</span>}
            </li>
          ))}
      </ul>
    </>
  )
}
