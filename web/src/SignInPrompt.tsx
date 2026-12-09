// Inline Fix prompt for signed-out, paused, and quota-exhausted states.
import type { Provider } from './auth'

export type FixPromptKind = 'sign-in' | 'paused' | 'user-quota' | 'global-quota'

const PROVIDER_LABEL: Record<Provider, string> = {
  github: 'GitHub',
  google: 'Google',
}

type Props = {
  kind: FixPromptKind
  providers: readonly Provider[]
  limit?: number
  canReplay: boolean
  onSignIn: (provider: Provider) => void
  onWatchReplay: () => void
}

export function SignInPrompt({ kind, providers, limit = 10, canReplay, onSignIn, onWatchReplay }: Props) {
  let message: string
  switch (kind) {
    case 'sign-in':
      message = 'Live fixes send your circuit to Gemini or Groq.'
      break
    case 'paused':
      message = 'Live runs are paused right now. Load an example to watch a replay.'
      break
    case 'user-quota':
      message = `You have used all ${limit} live fixes for today. Quota resets at 00:00 UTC.`
      break
    case 'global-quota':
      message = 'Daily live-fix capacity has been reached for today. Try again after 00:00 UTC, or watch a replay.'
      break
  }

  return (
    <div className="fix-prompt">
      <p className="note">{message}</p>
      {kind === 'sign-in' && providers.length > 0 && (
        <div className="fix-prompt-actions">
          {providers.map((p) => (
            <button
              key={p}
              type="button"
              aria-label={`Sign in with ${PROVIDER_LABEL[p]}`}
              onClick={() => onSignIn(p)}
            >
              {`Sign in with ${PROVIDER_LABEL[p]}`}
            </button>
          ))}
        </div>
      )}
      {(kind === 'user-quota' || kind === 'global-quota') && canReplay && (
        <div className="fix-prompt-actions">
          <button type="button" onClick={onWatchReplay}>Watch replay</button>
        </div>
      )}
    </div>
  )
}
