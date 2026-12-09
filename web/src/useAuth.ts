// React hook tracking /api/config + /api/auth/me auth and quota state.
import { useCallback, useEffect, useState } from 'react'
import { fetchAuth, SIGNED_OUT, signOut, type Auth } from './auth'

export function useAuth() {
  const [auth, setAuth] = useState<Auth>(SIGNED_OUT)
  const [loaded, setLoaded] = useState(false)

  const refresh = useCallback(async () => {
    const next = await fetchAuth()
    setAuth(next)
    setLoaded(true)
    return next
  }, [])

  useEffect(() => {
    let cancelled = false
    void fetchAuth().then((next) => {
      if (!cancelled) {
        setAuth(next)
        setLoaded(true)
      }
    })
    return () => { cancelled = true }
  }, [])

  const clear = useCallback(() => {
    setAuth((prev) => ({ ...prev, user: null, csrf: null, quota: null }))
  }, [])

  const signOutNow = useCallback(async () => {
    try {
      await signOut(auth.csrf)
    } finally {
      clear()
    }
  }, [auth.csrf, clear])

  return { auth, loaded, refresh, clear, signOutNow }
}
