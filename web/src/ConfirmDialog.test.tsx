// @vitest-environment happy-dom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { ConfirmDialog } from './ConfirmDialog'

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

let host: HTMLDivElement
let root: Root

beforeEach(() => {
  if (!HTMLDialogElement.prototype.showModal) {
    HTMLDialogElement.prototype.showModal = function showModal() { this.setAttribute('open', '') }
  }
  if (!HTMLDialogElement.prototype.close) {
    HTMLDialogElement.prototype.close = function close() { this.removeAttribute('open') }
  }
  host = document.createElement('div')
  document.body.append(host)
  root = createRoot(host)
})

afterEach(() => { act(() => root.unmount()); host.remove() })

it('opens modally, focuses Cancel, handles Escape cancel, and restores opener focus', () => {
  const opener = document.createElement('button')
  opener.textContent = 'Trigger'
  document.body.append(opener)
  opener.focus()

  const onConfirm = vi.fn()
  const onCancel = vi.fn()
  act(() => {
    root.render(
      <ConfirmDialog
        open
        title="Discard your edits?"
        body="Switching examples replaces your drawing."
        confirmLabel="Discard and switch"
        onConfirm={onConfirm}
        onCancel={onCancel}
      />,
    )
  })

  const dialog = host.querySelector('dialog')!
  expect(dialog.open).toBe(true)
  expect(dialog.textContent).toContain('Discard your edits?')
  expect(dialog.textContent).toContain('Switching examples replaces your drawing.')

  const cancelBtn = [...dialog.querySelectorAll('button')].find((b) => b.textContent === 'Cancel')!
  expect(document.activeElement).toBe(cancelBtn)

  act(() => { dialog.dispatchEvent(new Event('cancel', { cancelable: true })) })
  expect(onCancel).toHaveBeenCalledTimes(1)

  const confirmBtn = [...dialog.querySelectorAll('button')].find((b) => b.textContent === 'Discard and switch')!
  act(() => { confirmBtn.click() })
  expect(onConfirm).toHaveBeenCalledTimes(1)

  act(() => {
    root.render(
      <ConfirmDialog
        open={false}
        title="Discard your edits?"
        body="Switching examples replaces your drawing."
        confirmLabel="Discard and switch"
        onConfirm={onConfirm}
        onCancel={onCancel}
      />,
    )
  })
  expect(dialog.open).toBe(false)
  expect(document.activeElement).toBe(opener)
  opener.remove()
})
