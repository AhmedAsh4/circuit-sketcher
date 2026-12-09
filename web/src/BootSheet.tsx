// Blueprint loading and boot-failure sheet shown over the stage while CircuitJS initializes.

type Props = {
  failed: boolean
  onReload: () => void
}

export function BootSheet({ failed, onReload }: Props) {
  if (failed) {
    return (
      <div className="boot-sheet is-failed" role="alert">
        <p>The circuit bench did not load.</p>
        <button type="button" onClick={onReload}>Reload bench</button>
      </div>
    )
  }
  return (
    <div className="boot-sheet" role="status" aria-live="polite">
      <p>Loading circuit bench...</p>
      <div className="boot-rule" aria-hidden="true">
        <span className="boot-fill" />
      </div>
    </div>
  )
}
