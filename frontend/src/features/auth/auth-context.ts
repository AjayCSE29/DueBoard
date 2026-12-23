import type { Session, User } from '@supabase/supabase-js'
import { createContext, useContext } from 'react'

import type { ApiCredential } from '../../lib/api-client'
import type { DemoSessionSummary } from '../../lib/demo-session'

export type AuthMode = 'restoring' | 'normal' | 'demo' | 'demo_unavailable'
export type AuthStatus =
  'loading' | 'authenticated' | 'unauthenticated' | 'demo' | 'demo_unavailable'

export interface AuthContextValue {
  mode: AuthMode
  status: AuthStatus
  session: Session | null
  user: User | null
  demo: DemoSessionSummary | null
  demoEntryEnabled: boolean
  normalAuthConfigured: boolean
  demoNotice: string | null
  signIn: (email: string, password: string) => Promise<void>
  signOut: () => Promise<void>
  enterDemo: () => Promise<void>
  exitDemo: () => Promise<DemoRevokeResult>
  resetDemo: () => Promise<void>
  retryDemoRestore: () => Promise<void>
  handleUnauthorized: () => void
  dismissDemoNotice: () => void
  getCredential: () => Promise<ApiCredential | null>
}

export interface DemoRevokeResult {
  confirmed: boolean
}

export const AuthContext = createContext<AuthContextValue | undefined>(undefined)

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext)
  if (!context) throw new Error('useAuth must be used within AuthProvider')
  return context
}
