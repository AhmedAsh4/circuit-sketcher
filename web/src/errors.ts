// Friendly error copy for network failures and HTTP replies without status digits or stack traces.

export const NETWORK = 'Could not reach the server. Check your connection and try again.'

export function messageFor(err: unknown): string {
  if (err instanceof TypeError) return NETWORK
  if (typeof navigator !== 'undefined' && navigator.onLine === false) return NETWORK
  return err instanceof Error ? err.message : String(err)
}

export function httpMessage(status: number, detail: unknown, fallback: string): string {
  if (typeof detail === 'string' && detail.length > 0) return detail
  if (status >= 500) return 'Something went wrong on our side. Try again.'
  if (status === 429) return 'Too many requests. Wait a moment and try again.'
  return fallback
}
