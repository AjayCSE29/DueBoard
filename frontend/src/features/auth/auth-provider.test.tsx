import type { Session, SupabaseClient } from '@supabase/supabase-js'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { AuthProvider } from './auth-provider'
import { useAuth } from './auth-context'

const session = {
  access_token: 'token',
  refresh_token: 'refresh',
  expires_in: 3600,
  expires_at: Math.floor(Date.now() / 1000) + 3600,
  token_type: 'bearer',
  user: {
    id: '22222222-2222-4222-8222-222222222222',
    email: 'owner@example.test',
  },
} as unknown as Session

function fakeClient(options: { signInError?: string } = {}) {
  return {
    auth: {
      getSession: vi.fn(() => Promise.resolve({ data: { session }, error: null })),
      onAuthStateChange: vi.fn(() => ({
        data: { subscription: { unsubscribe: vi.fn() } },
      })),
      signInWithPassword: vi.fn(() =>
        Promise.resolve({
          data: { user: null, session: null },
          error: options.signInError ? { message: options.signInError } : null,
        }),
      ),
      signOut: vi.fn(() => Promise.resolve({ error: null })),
    },
  } as unknown as SupabaseClient
}

function Probe() {
  const auth = useAuth()
  return (
    <div>
      <p>status:{auth.status}</p>
      <p>email:{auth.user?.email ?? 'none'}</p>
      <button type="button" onClick={() => void auth.signOut()}>
        Sign out
      </button>
      <button
        type="button"
        onClick={() => {
          void auth.signIn('owner@example.test', 'bad').catch((error: unknown) => {
            document.body.dataset.authError = error instanceof Error ? error.message : 'unknown'
          })
        }}
      >
        Attempt sign in
      </button>
    </div>
  )
}

describe('AuthProvider', () => {
  it('loads an existing session and exposes a sign-out action', async () => {
    const user = userEvent.setup()
    const client = fakeClient()
    render(
      <AuthProvider client={client}>
        <Probe />
      </AuthProvider>,
    )
    await waitFor(() => expect(screen.getByText('status:authenticated')).toBeVisible())
    expect(screen.getByText('email:owner@example.test')).toBeVisible()

    await user.click(screen.getByRole('button', { name: 'Sign out' }))
    // eslint-disable-next-line @typescript-eslint/unbound-method
    expect(client.auth.signOut).toHaveBeenCalledOnce()
  })

  it('maps Supabase sign-in failures to a safe message', async () => {
    const user = userEvent.setup()
    render(
      <AuthProvider client={fakeClient({ signInError: 'Invalid login credentials' })}>
        <Probe />
      </AuthProvider>,
    )
    await waitFor(() => expect(screen.getByText('status:authenticated')).toBeVisible())
    await user.click(screen.getByRole('button', { name: 'Attempt sign in' }))
    await waitFor(() =>
      expect(document.body.dataset.authError).toBe('The email or password is incorrect.'),
    )
  })
})
