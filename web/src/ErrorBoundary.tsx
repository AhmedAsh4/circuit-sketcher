// Top-level React error boundary rendering a Blueprint recovery screen.
import { Component, type ErrorInfo, type ReactNode } from 'react'

type Props = { children: ReactNode }
type State = { hasError: boolean }

export class ErrorBoundary extends Component<Props, State> {
  state: State = { hasError: false }

  static getDerivedStateFromError(): State {
    return { hasError: true }
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error(error, info)
  }

  render() {
    if (this.state.hasError) {
      return (
        <main className="error-fallback">
          <h1>Something went wrong</h1>
          <p>The bench hit an error it could not recover from.</p>
          <div className="error-fallback-actions">
            <button type="button" className="primary" onClick={() => window.location.reload()}>
              Reload bench
            </button>
            <a className="link" href="/contact">Contact support</a>
          </div>
        </main>
      )
    }
    return this.props.children
  }
}
