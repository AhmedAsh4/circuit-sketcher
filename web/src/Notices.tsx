// Dismissible Blueprint status and error notices; never uses ul/li so live-check observers stay isolated.

export type Notice = {
  id: number
  kind: 'success' | 'error'
  text: string
}

type Props = {
  notices: readonly Notice[]
  onDismiss: (id: number) => void
}

export function Notices({ notices, onDismiss }: Props) {
  if (notices.length === 0) return null
  return (
    <div className="notices">
      {notices.map((n) => (
        <div
          key={n.id}
          className={n.kind === 'error' ? 'notice is-error' : 'notice is-success'}
          role={n.kind === 'error' ? 'alert' : 'status'}
          aria-live={n.kind === 'error' ? undefined : 'polite'}
        >
          <span>{n.text}</span>
          <button
            type="button"
            className="text notice-dismiss"
            aria-label="Dismiss notice"
            onClick={() => onDismiss(n.id)}
          >
            Dismiss
          </button>
        </div>
      ))}
    </div>
  )
}
