import type { Example } from './gallery'

type Props = {
  examples: readonly Example[]
  example: number
  locked: boolean
  liveRuns: boolean
  showAbout: boolean
  onExample: (index: number) => void
  onAbout: () => void
}

const GROUPS = [['starter', 'Starter'], ['harder', 'Harder']] as const

export function TopBar({ examples, example, locked, liveRuns, showAbout, onExample, onAbout }: Props) {
  return (
    <header className="topbar">
      <h1>Circuit Sketcher</h1>
      <select aria-label="Start from an example" value={example} disabled={locked}
        onChange={(e) => onExample(Number(e.target.value))}>
        {GROUPS.map(([level, label]) => (
          <optgroup key={level} label={label}>
            {examples.flatMap((g, i) => (g.level === level ? [<option key={g.id} value={i}>{g.name}</option>] : []))}
          </optgroup>
        ))}
      </select>
      <p className="run-mode">{liveRuns ? 'Live runs' : 'Replays of real runs'}</p>
      <button type="button" className="link" onClick={onAbout}>{showAbout ? 'Back' : 'About'}</button>
    </header>
  )
}
