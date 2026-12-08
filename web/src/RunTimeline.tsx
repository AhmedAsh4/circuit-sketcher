// The run as the graph's fixed steps: each row a state word, the step, and its time once it ends.
import { STEP_LABELS, type Step } from './runState'

type Props = {
  steps: Step[]
  // While the run is live, the steps it has not reached yet are listed as waiting.
  live: boolean
  // Replays play back with their gaps shortened, so their times are not the recorded run's.
  showElapsed?: boolean
}

type Row = { label: string; state: Step['state'] | 'waiting'; elapsedMs: number | null }

const seconds = (ms: number) => `${(ms / 1000).toFixed(1)} s`

function rounds(steps: Step[]): Step[][] {
  const byRound = new Map<number, Step[]>()
  for (const step of steps) byRound.set(step.round, [...(byRound.get(step.round) ?? []), step])
  return byRound.size ? [...byRound.values()] : [[]]
}

function rowsOf(steps: Step[], open: boolean): Row[] {
  const done: Row[] = steps.map((s) => ({
    label: s.label, state: s.state, elapsedMs: s.endedMs === null ? null : s.endedMs - s.startedMs,
  }))
  if (!open) return done
  const reached = steps.length ? STEP_LABELS.indexOf(steps.at(-1)!.label as (typeof STEP_LABELS)[number]) + 1 : 0
  return [...done, ...STEP_LABELS.slice(reached).map((label) => ({ label, state: 'waiting' as const, elapsedMs: null }))]
}

export function RunTimeline({ steps, live, showElapsed = true }: Props) {
  const all = rounds(steps)
  return (
    <div className="timeline">
      {all.map((round, i) => (
        <div key={i}>
          {i > 0 && <p className="timeline-round">{`Round ${i + 1}`}</p>}
          <ol>
            {rowsOf(round, live && i === all.length - 1).map((row, j) => (
              <li key={j} className={`step is-${row.state}`}>
                <span className="step-state">{row.state}</span>
                <span className="step-label">{row.label}</span>
                {showElapsed && row.elapsedMs !== null && (
                  <span className="step-elapsed num">{seconds(row.elapsedMs)}</span>
                )}
              </li>
            ))}
          </ol>
        </div>
      ))}
    </div>
  )
}
