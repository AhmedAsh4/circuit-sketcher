import { useCallback, useEffect, useRef, useState } from 'react'
import { clearPending, peekPending, signIn, type PendingCircuit, type Provider } from './auth'
import { BootSheet } from './BootSheet'
import { createCheckLoop, postCheck, type CheckLoop, type CheckResponse } from './checkLoop'
import { circuitjsUrl, skinCircuitJS, snapshotSvg, stripSimState, waitForSim, type Sim } from './circuitjs'
import { ConfirmDialog } from './ConfirmDialog'
import { CookieNotice } from './CookieNotice'
import { messageFor } from './errors'
import { GALLERY } from './gallery'
import { Inspector } from './Inspector'
import { addMarkers } from './markers'
import { Notices, type Notice } from './Notices'
import { touchedParts } from './opText'
import { ProofPanel } from './ProofPanel'
import { SignInPrompt, type FixPromptKind } from './SignInPrompt'
import { TopBar } from './TopBar'
import { useAuth } from './useAuth'
import { useFrameFocus } from './useFrameFocus'
import { useRun } from './useRun'
import './app.css'

const WORKING = 'The agent is working. The drawing is read-only until it finishes'
const WAITING = 'Waiting for your approval. The drawing is read-only until it finishes'

// The check taken when Fix it was clicked, and the parts the approved ops name, until the check after the run.
type Pending = { before: CheckResponse | null; touched: Set<string>; started: boolean }
type Proof = { before: CheckResponse | null; after: CheckResponse; touched: string[] }

export default function App() {
  const iframe = useRef<HTMLIFrameElement>(null)
  useFrameFocus(iframe)
  const loop = useRef<CheckLoop | null>(null)
  // The drawing as CircuitJS exports it once the example has loaded; a different export means the user edited.
  const lastExport = useRef<string | null>(null)
  const baseline = useRef<string | null>(null)
  const [initialPending] = useState<PendingCircuit | null>(peekPending)
  const pendingAuthRef = useRef<PendingCircuit | null>(initialPending)
  const returnedFromSignInRef = useRef(initialPending !== null)
  const nextNoticeId = useRef(1)

  const [sim, setSim] = useState<Sim | null>(null)
  const simRef = useRef<Sim | null>(null)
  const [bootFailed, setBootFailed] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<CheckResponse | null>(null)
  const [stale, setStale] = useState(false)
  const [edited, setEdited] = useState(false)
  const [markedSvg, setMarkedSvg] = useState<string | null>(null)
  const [example, setExample] = useState(() => (
    initialPending && Number.isInteger(initialPending.example) && initialPending.example >= 0 && initialPending.example < GALLERY.length
      ? initialPending.example
      : 0
  ))
  const [proof, setProof] = useState<Proof | null>(null)
  const [notices, setNotices] = useState<Notice[]>([])
  const [promptKind, setPromptKind] = useState<'sign-in' | 'paused' | null>(null)
  const [confirm, setConfirm] = useState<{ kind: 'example'; next: number } | { kind: 'sign-out' } | null>(null)

  const pending = useRef<Pending | null>(null)
  const activeRef = useRef(false)
  const statusRef = useRef<string>('idle')

  const { auth, loaded: authLoaded, refresh: refreshAuth, clear: clearAuth, signOutNow } = useAuth()
  const authRef = useRef(auth)
  useEffect(() => { authRef.current = auth })

  const pushNotice = useCallback((kind: Notice['kind'], text: string) => {
    const id = nextNoticeId.current++
    setNotices((prev) => [...prev, { id, kind, text }])
  }, [])

  const dismissNotice = useCallback((id: number) => {
    setNotices((prev) => prev.filter((n) => n.id !== id))
  }, [])

  const run = useRun(sim, {
    csrf: auth.csrf,
    onHttpError: (status, message) => {
      if (status === 401) {
        clearAuth()
        pushNotice('error', 'Your session ended. Sign in again to run live fixes.')
      } else if (status === 429) {
        void refreshAuth()
        pushNotice('error', message)
      }
    },
    onRunStarted: () => { void refreshAuth() },
    onNoReplay: () => {
      setPromptKind(authRef.current.liveRuns ? 'sign-in' : 'paused')
    },
  })
  const { active, reset } = run
  const { view, preview } = run

  useEffect(() => {
    clearPending()
    const params = new URLSearchParams(window.location.search)
    const authError = params.get('auth_error')
    if (authError === 'cancelled') {
      returnedFromSignInRef.current = false
      pushNotice('error', 'Sign-in was cancelled.')
      window.history.replaceState(null, '', '/')
    } else if (authError === 'failed') {
      returnedFromSignInRef.current = false
      pushNotice('error', 'Sign-in failed. Try again.')
      window.history.replaceState(null, '', '/')
    }
  }, [pushNotice])

  useEffect(() => {
    if (!authLoaded || !returnedFromSignInRef.current) return
    returnedFromSignInRef.current = false
    if (auth.user) pushNotice('success', `Signed in as ${auth.user.display_name}.`)
  }, [authLoaded, auth.user, pushNotice])

  useEffect(() => {
    const frame = iframe.current
    if (!frame) return
    waitForSim(frame).then((s) => { simRef.current = s; skinCircuitJS(frame); setSim(s) }, () => setBootFailed(true))
  }, [])

  useEffect(() => {
    const targetSim = simRef.current
    if (!sim || !targetSim) return
    const checks = createCheckLoop({
      exportCircuit: () => (lastExport.current = targetSim.exportCircuit()),
      post: postCheck,
      onResult: (r) => {
        baseline.current ??= lastExport.current ? stripSimState(lastExport.current) : null
        const nowEdited = baseline.current !== null && lastExport.current !== null
          && stripSimState(lastExport.current) !== baseline.current
        setEdited(nowEdited)
        const p = pending.current
        // The first check after a finished run is the proof's "after"; a rejected or failed run proves nothing.
        if (p?.started && !activeRef.current) {
          pending.current = null
          if (statusRef.current === 'done' && p.touched.size > 0) setProof({ before: p.before, after: r, touched: [...p.touched] })
        }
        setError(null)
        setStale(false)
        setResult(r)
        if (!r.issues.some((i) => i.severity === 'error')) setPromptKind(null)
        snapshotSvg(targetSim).then((svg) => setMarkedSvg(addMarkers(svg, r.issues)), () => setMarkedSvg(null))
      },
      onError: (err) => {
        pending.current = null
        setStale(false)
        setError(err)
      },
    })
    loop.current = checks
    targetSim.onanalyze = checks.trigger
    return () => { targetSim.onanalyze = undefined; checks.dispose() }
  }, [sim])

  // The agent edits the drawing while a run is active, so no checks run until it ends.
  useEffect(() => {
    activeRef.current = active
    if (active && pending.current) pending.current.started = true
    if (active) loop.current?.pause(); else loop.current?.resume()
  }, [active, sim])

  useEffect(() => { statusRef.current = view.status }, [view.status])

  // The parts the approved ops name; a rejected round names none.
  useEffect(() => {
    const { approval } = view
    const decision = approval?.decision
    if (!pending.current || !approval || !decision || decision.type === 'reject') return
    for (const id of touchedParts(decision.type === 'edit' ? decision.ops : approval.proposal.ops)) pending.current.touched.add(id)
  }, [view])

  useEffect(() => {
    if (!sim) return
    const restored = pendingAuthRef.current
    const activeRestore = restored && restored.example === example ? restored : null
    if (restored && !activeRestore) pendingAuthRef.current = null
    let cancelled = false
    reset()
    loop.current?.reset()
    baseline.current = null
    setEdited(Boolean(activeRestore?.edited))
    const xml = activeRestore ? activeRestore.xml : GALLERY[example].xml
    sim.importCircuit(xml).then(() => {
      if (cancelled) return
      pendingAuthRef.current = null
      baseline.current = activeRestore?.edited
        ? stripSimState(GALLERY[example].xml)
        : stripSimState(sim.exportCircuit())
      loop.current?.trigger()
    })
    return () => { cancelled = true }
  }, [sim, example, reset])

  const hasError = result?.issues.some((i) => i.severity === 'error') ?? false
  const quotaKind: 'user-quota' | 'global-quota' | null = auth.liveRuns && auth.user && auth.quota
    ? (auth.quota.remaining <= 0 ? 'user-quota' : auth.quota.global_exhausted ? 'global-quota' : null)
    : null

  function isDrawingEdited(): boolean {
    if (!sim || baseline.current === null) return false
    return stripSimState(sim.exportCircuit()) !== baseline.current
  }

  function handleSignIn(provider: Provider) {
    const xml = sim ? sim.exportCircuit() : GALLERY[example].xml
    signIn(provider, { example, xml, edited: isDrawingEdited() })
  }

  async function performSignOut() {
    reset()
    setPromptKind(null)
    try {
      await signOutNow()
      pushNotice('success', 'Signed out.')
    } catch (err) {
      pushNotice('error', messageFor(err))
    }
  }

  function handleSignOut() {
    if (view.status === 'awaiting') {
      setConfirm({ kind: 'sign-out' })
      return
    }
    void performSignOut()
  }

  function applyExampleSwitch(next: number) {
    pending.current = null
    setProof(null)
    setPromptKind(null)
    setResult(null)
    setMarkedSvg(null)
    setError(null)
    setStale(false)
    setEdited(false)
    setExample(next)
  }

  function requestExampleSwitch(next: number) {
    if (isDrawingEdited()) {
      setConfirm({ kind: 'example', next })
      return
    }
    applyExampleSwitch(next)
  }

  function watchReplay() {
    if (!sim) return
    setProof(null)
    setPromptKind(null)
    setStale(true)
    pending.current = { before: result, touched: new Set(), started: false }
    run.startReplay(GALLERY[example].id, GALLERY[example].xml)
  }

  function fixIt() {
    if (!sim) return
    setProof(null)
    const nowEdited = isDrawingEdited()
    setEdited(nowEdited)
    if (!auth.liveRuns) {
      if (nowEdited) {
        setPromptKind('paused')
        return
      }
      watchReplay()
      return
    }
    if (!auth.user) {
      if (nowEdited) {
        setPromptKind('sign-in')
        return
      }
      watchReplay()
      return
    }
    if (quotaKind) return
    setPromptKind(null)
    setStale(true) // the issue list is out of date until the check after the run
    pending.current = { before: result, touched: new Set(), started: false }
    run.startLive()
  }

  const awaiting = view.status === 'awaiting'
  const showing = awaiting && preview.mode !== 'none'
  const band = showing ? (preview.mode === 'proposal' ? 'Showing the proposed fix' : 'Showing the current drawing')
    : awaiting ? WAITING : WORKING

  const canFix = hasError && !active && !stale
  const effectivePrompt: FixPromptKind | null = canFix ? (auth.user ? quotaKind : promptKind) : null
  const fixPromptNode = effectivePrompt ? (
    <SignInPrompt
      kind={effectivePrompt}
      providers={auth.providers}
      limit={auth.quota?.limit}
      canReplay={!edited}
      onSignIn={handleSignIn}
      onWatchReplay={watchReplay}
    />
  ) : null

  return (
    <div className="app">
      <TopBar
        examples={GALLERY}
        example={example}
        locked={active}
        auth={auth}
        onExample={requestExampleSwitch}
        onSignIn={handleSignIn}
        onSignOut={handleSignOut}
      />
      <main>
        <div className="stage">
          <iframe ref={iframe} title="CircuitJS" src={circuitjsUrl(__CJS_ENTRY__)} />
          {sim === null && <BootSheet failed={bootFailed} onReload={() => window.location.reload()} />}
          {active && <div className="overlay" role="status"><span className="band">{band}</span></div>}
          {showing && (
            <button type="button" className="band-toggle" onClick={() => void run.togglePreview()}>
              {preview.mode === 'proposal' ? 'Show current drawing' : 'Show the proposed fix'}
            </button>
          )}
        </div>
        <aside>
          <Notices notices={notices} onDismiss={dismissNotice} />
          <Inspector
            view={view}
            result={result}
            error={error}
            markedSvg={markedSvg}
            canFix={canFix}
            bootFailed={bootFailed}
            fixDisabled={quotaKind !== null}
            fixPrompt={fixPromptNode}
            onFix={fixIt}
            onDecision={run.decide}
            previewNote={preview.error}
            proof={proof && <ProofPanel before={proof.before} after={proof.after} touched={proof.touched} />}
          />
        </aside>
      </main>
      <CookieNotice />
      <ConfirmDialog
        open={confirm !== null}
        title={confirm?.kind === 'sign-out' ? 'Sign out now?' : 'Discard your edits?'}
        body={
          confirm?.kind === 'sign-out'
            ? 'The proposed fix waiting for your approval will be dropped.'
            : 'Switching examples replaces your drawing.'
        }
        confirmLabel={confirm?.kind === 'sign-out' ? 'Sign out' : 'Discard and switch'}
        onCancel={() => setConfirm(null)}
        onConfirm={() => {
          const current = confirm
          setConfirm(null)
          if (current?.kind === 'example') applyExampleSwitch(current.next)
          else if (current?.kind === 'sign-out') void performSignOut()
        }}
      />
    </div>
  )
}
