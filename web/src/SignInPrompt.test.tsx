// @vitest-environment happy-dom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { SignInPrompt } from './SignInPrompt'

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

let host: HTMLDivElement
let root: Root

beforeEach(() => { host = document.createElement('div'); document.body.append(host); root = createRoot(host) })
afterEach(() => { act(() => root.unmount()); host.remove() })

it('renders sign-in copy and provider buttons', () => {
  const onSignIn = vi.fn()
  act(() => {
    root.render(
      <SignInPrompt
        kind="sign-in"
        providers={['github', 'google']}
        canReplay={false}
        onSignIn={onSignIn}
        onWatchReplay={vi.fn()}
      />,
    )
  })
  expect(host.textContent).toContain('Live fixes send your circuit to Gemini or Groq.')
  const gh = host.querySelector<HTMLButtonElement>('button[aria-label="Sign in with GitHub"]')!
  act(() => { gh.click() })
  expect(onSignIn).toHaveBeenCalledWith('github')
})

it('renders paused, user-quota, and global-quota variants with optional Watch replay', () => {
  const onWatchReplay = vi.fn()
  act(() => {
    root.render(
      <SignInPrompt kind="paused" providers={[]} canReplay={false} onSignIn={vi.fn()} onWatchReplay={onWatchReplay} />,
    )
  })
  expect(host.textContent).toContain('Live runs are paused right now. Load an example to watch a replay.')

  act(() => {
    root.render(
      <SignInPrompt kind="user-quota" providers={[]} limit={10} canReplay onSignIn={vi.fn()} onWatchReplay={onWatchReplay} />,
    )
  })
  expect(host.textContent).toContain('You have used all 10 live fixes for today. Quota resets at 00:00 UTC.')
  const replayBtn = [...host.querySelectorAll('button')].find((b) => b.textContent === 'Watch replay')!
  act(() => { replayBtn.click() })
  expect(onWatchReplay).toHaveBeenCalledTimes(1)

  act(() => {
    root.render(
      <SignInPrompt kind="global-quota" providers={[]} canReplay={false} onSignIn={vi.fn()} onWatchReplay={onWatchReplay} />,
    )
  })
  expect(host.textContent).toContain('Daily live-fix capacity has been reached for today. Try again after 00:00 UTC, or watch a replay.')
  expect([...host.querySelectorAll('button')].find((b) => b.textContent === 'Watch replay')).toBeUndefined()
})
