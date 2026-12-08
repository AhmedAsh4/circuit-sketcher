import { useEffect, type RefObject } from 'react'

// A browser never matches :focus-visible on an iframe once focus moves into its document, so a keyboard
// user would lose the focus ring at the canvas. This marks the frame with `data-keyboard-focus` when focus
// arrives by Tab (a Tab keydown in this document just before the window blurs into the frame) and clears
// it when focus comes back. A click into the canvas never sets it. app.css draws the ring.
export function useFrameFocus(frame: RefObject<HTMLIFrameElement | null>) {
  useEffect(() => {
    let viaTab = false
    const mark = (on: boolean) => {
      const el = frame.current
      if (!el) return
      if (on) el.setAttribute('data-keyboard-focus', '')
      else el.removeAttribute('data-keyboard-focus')
    }
    const onKeyDown = (e: KeyboardEvent) => { viaTab = e.key === 'Tab' }
    const onPointerDown = () => { viaTab = false }
    const onFocusIn = (e: FocusEvent) => { if (e.target !== frame.current) viaTab = false }
    const onBlur = () => { if (viaTab && document.activeElement === frame.current) mark(true) }
    const onFocus = () => { viaTab = false; mark(false) }
    window.addEventListener('keydown', onKeyDown, true)
    window.addEventListener('pointerdown', onPointerDown, true)
    window.addEventListener('focusin', onFocusIn, true)
    window.addEventListener('blur', onBlur)
    window.addEventListener('focus', onFocus)
    return () => {
      window.removeEventListener('keydown', onKeyDown, true)
      window.removeEventListener('pointerdown', onPointerDown, true)
      window.removeEventListener('focusin', onFocusIn, true)
      window.removeEventListener('blur', onBlur)
      window.removeEventListener('focus', onFocus)
    }
  }, [frame])
}
