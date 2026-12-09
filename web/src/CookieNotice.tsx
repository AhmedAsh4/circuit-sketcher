// Quiet dismissible essential-cookie bar at the bottom of the bench.
import { useState } from 'react'

export const COOKIE_NOTICE_KEY = 'cs_cookie_notice_dismissed'

function shouldShowNotice(): boolean {
  try {
    return localStorage.getItem(COOKIE_NOTICE_KEY) !== '1'
  } catch {
    return false
  }
}

export function CookieNotice() {
  const [visible, setVisible] = useState(shouldShowNotice)

  if (!visible) return null

  function dismiss() {
    try {
      localStorage.setItem(COOKIE_NOTICE_KEY, '1')
    } catch {
      // Storage disabled; still dismiss for this session.
    }
    setVisible(false)
  }

  return (
    <div className="cookie-notice" role="region" aria-label="Cookie notice">
      <p>Circuit Sketcher uses essential cookies only for sign-in. No analytics or tracking.</p>
      <div className="cookie-notice-actions">
        <a href="/cookies">Cookie policy</a>
        <button type="button" onClick={dismiss}>Got it</button>
      </div>
    </div>
  )
}
