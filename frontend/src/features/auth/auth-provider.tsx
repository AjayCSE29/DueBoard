import type { Session, SupabaseClient } from '@supabase/supabase-js'
import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'

import { AuthContext, type AuthStatus } from './auth-context'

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

export function AuthProvider({
  client,
  children,
}: {
  client: SupabaseClient
  children: ReactNode
}) {
  const [status, setStatus] = useState<AuthStatus>('loading')
  const [session, setSession] = useState<Session | null>(null)

  useEffect(() => {
    let active = true
    void client.auth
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
    const { data } = client.auth.onAuthStateChange((_event, nextSession) => {
      setSession(nextSession)
      setStatus(nextSession ? 'authenticated' : 'unauthenticated')
    })
    return () => {
      active = false
      data.subscription.unsubscribe()
    }
  }, [client])

  const signIn = useCallback(
    async (email: string, password: string) => {
      const { error } = await client.auth.signInWithPassword({ email, password })
      if (error) throw new Error(authErrorMessage(error.message))
    },
    [client],
  )

  const signOut = useCallback(async () => {
    await client.auth.signOut()
    setSession(null)
    setStatus('unauthenticated')
  }, [client])

  const getAccessToken = useCallback(async () => {
    const { data } = await client.auth.getSession()
    return data.session?.access_token ?? null
  }, [client])

  const value = useMemo(
    () => ({
      status,
      session,
      user: session?.user ?? null,
      signIn,
      signOut,
      getAccessToken,
    }),
    [status, session, signIn, signOut, getAccessToken],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
