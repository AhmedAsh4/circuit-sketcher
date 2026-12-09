import type { Auth, Provider } from './auth'
import type { Example } from './gallery'

type Props = {
  examples: readonly Example[]
  example: number
  locked: boolean
  auth: Auth
  onExample: (index: number) => void
  onSignIn: (provider: Provider) => void
  onSignOut: () => void
}

const GROUPS = [['starter', 'Starter'], ['harder', 'Harder']] as const
const PROVIDER_LABEL: Record<Provider, string> = {
  github: 'GitHub',
  google: 'Google',
}

export function TopBar({ examples, example, locked, auth, onExample, onSignIn, onSignOut }: Props) {
  return (
    <header className="topbar">
      <h1>Circuit Sketcher</h1>
      <select
        aria-label="Start from an example"
        value={example}
        disabled={locked}
        onChange={(e) => onExample(Number(e.target.value))}
      >
        {GROUPS.map(([level, label]) => (
          <optgroup key={level} label={label}>
            {examples.flatMap((g, i) => (g.level === level ? [<option key={g.id} value={i}>{g.name}</option>] : []))}
          </optgroup>
        ))}
      </select>
      {!auth.liveRuns ? (
        <p className="run-mode">Replays of real runs</p>
      ) : auth.user ? (
        <div className="auth-controls">
          <span className="run-mode num">
            {auth.quota ? `Live · ${auth.quota.remaining} of ${auth.quota.limit} left` : 'Live'}
          </span>
          <span className="auth-user">{auth.user.display_name}</span>
          <button type="button" className="link auth-signout" onClick={onSignOut}>Sign out</button>
        </div>
      ) : (
        <div className="auth-controls">
          <span className="run-mode">Replays</span>
          {auth.providers.length > 0 && (
            <>
              <span className="auth-sep" aria-hidden="true">|</span>
              <span className="auth-label">Sign in:</span>
              {auth.providers.map((p) => (
                <button
                  key={p}
                  type="button"
                  className="auth-btn"
                  aria-label={`Sign in with ${PROVIDER_LABEL[p]}`}
                  onClick={() => onSignIn(p)}
                >
                  {PROVIDER_LABEL[p]}
                </button>
              ))}
            </>
          )}
        </div>
      )}
      <a className="link topbar-about" href="/about">About</a>
    </header>
  )
}
