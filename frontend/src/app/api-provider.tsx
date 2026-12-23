import { useCallback, useMemo, type ReactNode } from 'react'

import { useToast } from '../components/ui/toast-context'
import { useAuth } from '../features/auth/auth-context'
import { ApiClient } from '../lib/api-client'
import type { AppEnv } from '../lib/env'
import { ApiContext } from './api-context'

export function ApiProvider({ env, children }: { env: AppEnv; children: ReactNode }) {
  const auth = useAuth()
  const { showToast } = useToast()

  const onUnauthorized = useCallback(() => {
    if (auth.mode === 'demo') {
      showToast({
        title: 'Demo session expired',
        description: 'Start a new synthetic demo to continue.',
        variant: 'error',
      })
      auth.handleUnauthorized()
      return
    }
    showToast({
      title: 'Session expired',
      description: 'Please sign in again to continue.',
      variant: 'error',
    })
    void auth.signOut()
  }, [auth, showToast])

  const client = useMemo(
    () =>
      new ApiClient({
        baseUrl: env.VITE_API_BASE_URL,
        getCredential: auth.getCredential,
        onUnauthorized,
      }),
    [auth.getCredential, env.VITE_API_BASE_URL, onUnauthorized],
  )

  return <ApiContext.Provider value={client}>{children}</ApiContext.Provider>
}
