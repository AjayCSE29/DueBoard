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
        getAccessToken: auth.getAccessToken,
        onUnauthorized,
      }),
    [auth.getAccessToken, env.VITE_API_BASE_URL, onUnauthorized],
  )

  return <ApiContext.Provider value={client}>{children}</ApiContext.Provider>
}
