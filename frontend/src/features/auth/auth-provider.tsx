import type { Session, SupabaseClient } from '@supabase/supabase-js'
import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'

import type { ApiCredential } from '../../lib/api-client'
import { ApiError } from '../../lib/api-client'
import {
  DemoSessionService,
  createDemoTokenStore,
  type DemoSessionSummary,
} from '../../lib/demo-session'
import type { AppEnv } from '../../lib/env'
import { createSupabaseClient } from '../../lib/supabase'
import { AuthContext, type AuthMode, type AuthStatus, type DemoRevokeResult } from './auth-context'

function authErrorMessage(message: string): string {
  const normalized = message.toLowerCase()
  if (normalized.includes('invalid login credentials')) {
    return 'The email or password is incorrect.'
  }
  if (normalized.includes('email not confirmed')) {
    return 'Please confirm your email address before signing in.'
  }
  return 'Sign-in failed. Please try again.'
}

export function AuthProvider({ env, children }: { env: AppEnv; children: ReactNode }) {
  const demoService = useMemo(
    () => new DemoSessionService(env.VITE_API_BASE_URL, createDemoTokenStore()),
    [env.VITE_API_BASE_URL],
  )
  const normalAuthConfigured = Boolean(env.VITE_SUPABASE_URL && env.VITE_SUPABASE_ANON_KEY)
  const [mode, setMode] = useState<AuthMode>(() =>
    demoService.hasStoredToken() ? 'restoring' : 'normal',
  )
  const [status, setStatus] = useState<AuthStatus>(() => {
    if (demoService.hasStoredToken()) return 'loading'
    return normalAuthConfigured ? 'loading' : 'unauthenticated'
  })
  const supabase = useMemo<SupabaseClient | null>(() => {
    if (mode === 'restoring' || mode === 'demo' || !normalAuthConfigured) return null
    if (!env.VITE_SUPABASE_URL || !env.VITE_SUPABASE_ANON_KEY) return null
    return createSupabaseClient(env.VITE_SUPABASE_URL, env.VITE_SUPABASE_ANON_KEY)
  }, [mode, normalAuthConfigured, env.VITE_SUPABASE_URL, env.VITE_SUPABASE_ANON_KEY])
  const [session, setSession] = useState<Session | null>(null)
  const [demo, setDemo] = useState<DemoSessionSummary | null>(null)
  const [demoNotice, setDemoNotice] = useState<string | null>(null)

  useEffect(() => {
    if (mode !== 'restoring') return
    let active = true
    void demoService
      .restore()
      .then((result) => {
        if (!active) return
        if (result.status === 'active') {
          setDemo(result.session)
          setMode('demo')
          setStatus('demo')
          setDemoNotice(null)
          return
        }
        setDemo(null)
        if (result.status === 'unavailable') {
          setMode('demo_unavailable')
          setStatus('demo_unavailable')
          setDemoNotice(result.message)
          return
        }
        setMode('normal')
        setStatus(normalAuthConfigured ? 'loading' : 'unauthenticated')
        setDemoNotice(result.status === 'invalid' ? result.message : null)
      })
      .catch(() => {
        if (!active) return
        setDemo(null)
        setMode('demo_unavailable')
        setStatus('demo_unavailable')
        setDemoNotice(
          'We could not verify your stored demo session. The session may still be valid; retry verification when the backend is available.',
        )
      })
    return () => {
      active = false
    }
  }, [demoService, mode, normalAuthConfigured])

  useEffect(() => {
    if (mode !== 'normal' || !supabase) return

    let active = true
    void supabase.auth
      .getSession()
      .then(({ data }) => {
        if (!active) return
        setSession(data.session)
        setStatus(data.session ? 'authenticated' : 'unauthenticated')
      })
      .catch(() => {
        if (!active) return
        setSession(null)
        setStatus('unauthenticated')
      })
    const { data } = supabase.auth.onAuthStateChange((_event, nextSession) => {
      setSession(nextSession)
      setStatus(nextSession ? 'authenticated' : 'unauthenticated')
    })
    return () => {
      active = false
      data.subscription.unsubscribe()
    }
  }, [mode, supabase])

  const signIn = useCallback(
    async (email: string, password: string) => {
      if (!supabase) throw new Error('Normal sign-in is not configured in this build.')
      const { error } = await supabase.auth.signInWithPassword({ email, password })
      if (error) throw new Error(authErrorMessage(error.message))
    },
    [supabase],
  )

  const signOut = useCallback(async () => {
    if (supabase) await supabase.auth.signOut()
    setSession(null)
    setStatus('unauthenticated')
  }, [supabase])

  const enterDemo = useCallback(async () => {
    if (demoService.hasStoredToken()) {
      throw new Error('Verify or clear the stored demo session before starting a new one.')
    }
    const issued = await demoService.issue()
    setDemo(issued)
    setDemoNotice(null)
    setMode('demo')
    setStatus('demo')
  }, [demoService])

  const exitDemo = useCallback(async (): Promise<DemoRevokeResult> => {
    const result = await demoService.revokeCurrent()
    setDemo(null)
    setMode('normal')
    setStatus(normalAuthConfigured ? 'loading' : 'unauthenticated')
    if (!result.confirmed) {
      setDemoNotice(
        'Your local demo session was cleared, but server-side revocation could not be confirmed.',
      )
    }
    return result
  }, [demoService, normalAuthConfigured])

  const resetDemo = useCallback(async () => {
    try {
      const issued = await demoService.reset()
      setDemo(issued)
      setDemoNotice(null)
      setStatus('demo')
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        demoService.clearToken()
        setDemo(null)
        setMode('normal')
        setStatus(normalAuthConfigured ? 'loading' : 'unauthenticated')
        setDemoNotice('Your synthetic demo session expired. Start a new demo to continue.')
      }
      throw error
    }
  }, [demoService, normalAuthConfigured])

  const handleUnauthorized = useCallback(() => {
    if (mode === 'demo') {
      demoService.clearToken()
      setDemo(null)
      setMode('normal')
      setStatus(normalAuthConfigured ? 'loading' : 'unauthenticated')
      setDemoNotice('Your synthetic demo session expired. Start a new demo to continue.')
      return
    }
    void signOut()
  }, [demoService, mode, signOut, normalAuthConfigured])

  const retryDemoRestore = useCallback(async () => {
    const result = await demoService.restore()
    if (result.status === 'active') {
      setDemo(result.session)
      setDemoNotice(null)
      setMode('demo')
      setStatus('demo')
      return
    }
    setDemo(null)
    if (result.status === 'unavailable') {
      setMode('demo_unavailable')
      setStatus('demo_unavailable')
      setDemoNotice(result.message)
      return
    }
    setMode('normal')
    setStatus(normalAuthConfigured ? 'loading' : 'unauthenticated')
    setDemoNotice(result.status === 'invalid' ? result.message : null)
  }, [demoService, normalAuthConfigured])

  const dismissDemoNotice = useCallback(() => setDemoNotice(null), [])

  const getCredential = useCallback(async (): Promise<ApiCredential | null> => {
    if (mode === 'demo') return demoService.getCredential()
    if (mode !== 'normal' || !supabase) return null
    const { data } = await supabase.auth.getSession()
    const token = data.session?.access_token
    return token ? { type: 'bearer', token } : null
  }, [demoService, mode, supabase])

  const value = useMemo(
    () => ({
      mode,
      status,
      session: mode === 'demo' ? null : session,
      user: mode === 'demo' ? null : (session?.user ?? null),
      demo,
      demoEntryEnabled: env.VITE_DEMO_ENTRY_ENABLED,
      normalAuthConfigured,
      demoNotice,
      signIn,
      signOut,
      enterDemo,
      exitDemo,
      resetDemo,
      retryDemoRestore,
      handleUnauthorized,
      dismissDemoNotice,
      getCredential,
    }),
    [
      mode,
      status,
      session,
      demo,
      env.VITE_DEMO_ENTRY_ENABLED,
      normalAuthConfigured,
      demoNotice,
      signIn,
      signOut,
      enterDemo,
      exitDemo,
      resetDemo,
      retryDemoRestore,
      handleUnauthorized,
      dismissDemoNotice,
      getCredential,
    ],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
