import type { Session, User } from '@supabase/supabase-js'
import type { ReactNode } from 'react'

import { AuthContext, type AuthContextValue } from '../features/auth/auth-context'
import { WorkspaceContext, type WorkspaceContextValue } from '../app/workspace-context'
import type { WorkspaceDetail, WorkspaceSummary } from '../features/workspaces/contracts'

export const TEST_WORKSPACE_ID = '11111111-1111-4111-8111-111111111111'
export const TEST_USER_ID = '22222222-2222-4222-8222-222222222222'

export const TEST_WORKSPACE: WorkspaceSummary = {
  id: TEST_WORKSPACE_ID,
  name: 'Demo Tutoring Workspace',
  role: 'owner',
  timezone: 'Asia/Kolkata',
  currency: 'INR',
  is_demo: false,
}

export const TEST_DETAIL: WorkspaceDetail = {
  ...TEST_WORKSPACE,
  role: 'owner',
  created_at: '2026-01-01T00:00:00+00:00',
}

export function fakeAuth(overrides: Partial<AuthContextValue> = {}): AuthContextValue {
  const user = {
    id: TEST_USER_ID,
    email: 'owner@example.test',
  } as unknown as User
  const session = { user, access_token: 'test-token' } as unknown as Session
  return {
    mode: 'normal',
    status: 'authenticated',
    session,
    user,
    demo: null,
    demoEntryEnabled: true,
    normalAuthConfigured: true,
    demoNotice: null,
    signIn: () => Promise.resolve(),
    signOut: () => Promise.resolve(),
    enterDemo: () => Promise.resolve(),
    exitDemo: () => Promise.resolve({ confirmed: true }),
    resetDemo: () => Promise.resolve(),
    retryDemoRestore: () => Promise.resolve(),
    handleUnauthorized: () => undefined,
    dismissDemoNotice: () => undefined,
    getCredential: () => Promise.resolve({ type: 'bearer', token: 'test-token' }),
    ...overrides,
  }
}

export function fakeWorkspace(
  overrides: Partial<WorkspaceContextValue> = {},
): WorkspaceContextValue {
  return {
    selectedWorkspaceId: TEST_WORKSPACE_ID,
    selectedWorkspace: TEST_WORKSPACE,
    detail: TEST_DETAIL,
    role: 'owner',
    workspaces: [TEST_WORKSPACE],
    isLoading: false,
    error: null,
    setSelectedWorkspaceId: () => undefined,
    refetch: () => undefined,
    ...overrides,
  }
}

export function withContexts({
  auth = fakeAuth(),
  workspace = fakeWorkspace(),
  children,
}: {
  auth?: AuthContextValue
  workspace?: WorkspaceContextValue
  children: ReactNode
}) {
  return (
    <AuthContext.Provider value={auth}>
      <WorkspaceContext.Provider value={workspace}>{children}</WorkspaceContext.Provider>
    </AuthContext.Provider>
  )
}
