import { Navigate, Outlet, useLocation } from 'react-router-dom'

import { useAuth } from '../features/auth/auth-context'
import { LoadingPage } from './loading-page'

export function ProtectedRoute() {
  const auth = useAuth()
  const location = useLocation()

  if (auth.status === 'loading' || auth.mode === 'restoring') {
    return <LoadingPage label="Checking your session" />
  }
  if (auth.status !== 'authenticated' && auth.status !== 'demo') {
    return <Navigate to="/sign-in" replace state={{ from: location }} />
  }
  return <Outlet />
}
