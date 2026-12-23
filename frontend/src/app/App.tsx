import { QueryClientProvider } from '@tanstack/react-query'
import { useMemo } from 'react'
import { createBrowserRouter, RouterProvider } from 'react-router-dom'

import { ToastProvider } from '../components/ui/toast'
import { AuthProvider } from '../features/auth/auth-provider'
import { readEnvironment, type AppEnv } from '../lib/env'
import { createQueryClient } from '../lib/query-client'
import { createSupabaseClient } from '../lib/supabase'
import { ApiProvider } from './api-provider'
import { ConfigScreen } from './config-screen'
import { appRoutes } from './router'

export function App() {
  const environment = useMemo(() => readEnvironment(), [])
  if (!environment.ok) return <ConfigScreen issues={environment.issues} />
  return <ConfiguredApp env={environment.env} />
}

function ConfiguredApp({ env }: { env: AppEnv }) {
  const supabase = useMemo(() => createSupabaseClient(env), [env])
  const queryClient = useMemo(() => createQueryClient(), [])
  const router = useMemo(() => createBrowserRouter(appRoutes), [])

  return (
    <ToastProvider>
      <QueryClientProvider client={queryClient}>
        <AuthProvider client={supabase}>
          <ApiProvider env={env}>
            <RouterProvider router={router} />
          </ApiProvider>
        </AuthProvider>
      </QueryClientProvider>
    </ToastProvider>
  )
}
