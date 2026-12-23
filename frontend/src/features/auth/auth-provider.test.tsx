import type { Session, SupabaseClient } from '@supabase/supabase-js'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { DEMO_TOKEN_STORAGE_KEY } from '../../lib/demo-session'
import type { AppEnv } from '../../lib/env'
import { AuthProvider } from './auth-provider'
import { useAuth } from './auth-context'

vi.mock('../../lib/supabase', () => ({
  createSupabaseClient: vi.fn(),
}))

import { createSupabaseClient } from '../../lib/supabase'

const mockedCreateSupabaseClient = vi.mocked(createSupabaseClient)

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

const normalEnv: AppEnv = {
  VITE_API_BASE_URL: 'http://api.test',
  VITE_DEMO_ENTRY_ENABLED: true,
  VITE_SUPABASE_URL: 'https://test.supabase.co',
  VITE_SUPABASE_ANON_KEY: 'test-anon-key',
}

const demoOnlyEnv: AppEnv = {
  VITE_API_BASE_URL: 'http://api.test',
  VITE_DEMO_ENTRY_ENABLED: true,
  VITE_SUPABASE_URL: null,
  VITE_SUPABASE_ANON_KEY: null,
}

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

function jsonResponse(payload: unknown, status = 200): Response {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function Probe() {
  const auth = useAuth()
  return (
    <div>
      <p>mode:{auth.mode}</p>
      <p>status:{auth.status}</p>
      <p>email:{auth.user?.email ?? 'none'}</p>
      <p>demo:{auth.demo?.label ?? 'none'}</p>
      <p>notice:{auth.demoNotice ?? 'none'}</p>
      <p>normal:{String(auth.normalAuthConfigured)}</p>
      <button type="button" onClick={() => void auth.signOut()}>
        Sign out
      </button>
      <button type="button" onClick={() => void auth.enterDemo()}>
        Enter demo
      </button>
      <button type="button" onClick={() => void auth.retryDemoRestore()}>
        Retry demo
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

beforeEach(() => {
  window.sessionStorage.clear()
  window.localStorage.clear()
  vi.unstubAllGlobals()
  mockedCreateSupabaseClient.mockReset()
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('AuthProvider', () => {
  it('loads a normal Supabase session and exposes sign-out', async () => {
    const user = userEvent.setup()
    const client = fakeClient()
    mockedCreateSupabaseClient.mockReturnValue(client)
    render(
      <AuthProvider env={normalEnv}>
        <Probe />
      </AuthProvider>,
    )

    await waitFor(() => expect(screen.getByText('mode:normal')).toBeVisible())
    await waitFor(() => expect(screen.getByText('status:authenticated')).toBeVisible())
    expect(screen.getByText('email:owner@example.test')).toBeVisible()

    await user.click(screen.getByRole('button', { name: 'Sign out' }))
    // eslint-disable-next-line @typescript-eslint/unbound-method
    expect(client.auth.signOut).toHaveBeenCalledOnce()
  })

  it('maps normal Supabase sign-in failures to a safe message', async () => {
    const user = userEvent.setup()
    mockedCreateSupabaseClient.mockReturnValue(
      fakeClient({ signInError: 'Invalid login credentials' }),
    )
    render(
      <AuthProvider env={normalEnv}>
        <Probe />
      </AuthProvider>,
    )
    await waitFor(() => expect(screen.getByText('status:authenticated')).toBeVisible())
    await user.click(screen.getByRole('button', { name: 'Attempt sign in' }))
    await waitFor(() =>
      expect(document.body.dataset.authError).toBe('The email or password is incorrect.'),
    )
  })

  it('does not instantiate Supabase in demo-only mode', async () => {
    render(
      <AuthProvider env={demoOnlyEnv}>
        <Probe />
      </AuthProvider>,
    )

    await waitFor(() => expect(screen.getByText('mode:normal')).toBeVisible())
    expect(screen.getByText('status:unauthenticated')).toBeVisible()
    expect(screen.getByText('normal:false')).toBeVisible()
    expect(mockedCreateSupabaseClient).not.toHaveBeenCalled()
  })

  it('restores a verified demo token without Supabase', async () => {
    window.sessionStorage.setItem(DEMO_TOKEN_STORAGE_KEY, 'demo-token')
    vi.stubGlobal(
      'fetch',
      vi.fn(() =>
        Promise.resolve(
          jsonResponse({
            expires_at: '2030-01-01T00:00:00+00:00',
            seed_version: 'demo.v1',
            label: 'Synthetic demo — not real data',
            active: true,
          }),
        ),
      ),
    )

    render(
      <AuthProvider env={demoOnlyEnv}>
        <Probe />
      </AuthProvider>,
    )

    await waitFor(() => expect(screen.getByText('mode:demo')).toBeVisible())
    expect(screen.getByText('status:demo')).toBeVisible()
    expect(screen.getByText('demo:Synthetic demo — not real data')).toBeVisible()
    expect(mockedCreateSupabaseClient).not.toHaveBeenCalled()
  })

  it('does not initialize configured Supabase auth when restoring a demo session', async () => {
    window.sessionStorage.setItem(DEMO_TOKEN_STORAGE_KEY, 'demo-token')
    vi.stubGlobal(
      'fetch',
      vi.fn(() =>
        Promise.resolve(
          jsonResponse({
            expires_at: '2030-01-01T00:00:00+00:00',
            seed_version: 'demo.v1',
            label: 'Synthetic demo — not real data',
            active: true,
          }),
        ),
      ),
    )

    render(
      <AuthProvider env={normalEnv}>
        <Probe />
      </AuthProvider>,
    )

    await waitFor(() => expect(screen.getByText('mode:demo')).toBeVisible())
    expect(mockedCreateSupabaseClient).not.toHaveBeenCalled()
  })

  it('retains a token after a transient restore outage and retries the same session', async () => {
    const user = userEvent.setup()
    window.sessionStorage.setItem(DEMO_TOKEN_STORAGE_KEY, 'recoverable-token')
    const fetchMock = vi
      .fn<(input: RequestInfo | URL, init?: RequestInit) => Promise<Response>>()
      .mockResolvedValueOnce(
        jsonResponse({ error: { code: 'demo_unavailable', message: 'No.' } }, 503),
      )
      .mockResolvedValue(
        jsonResponse({
          expires_at: '2030-01-01T00:00:00+00:00',
          seed_version: 'demo.v1',
          label: 'Synthetic demo — not real data',
          active: true,
        }),
      )
    vi.stubGlobal('fetch', fetchMock)

    render(
      <AuthProvider env={demoOnlyEnv}>
        <Probe />
      </AuthProvider>,
    )

    await waitFor(() => expect(screen.getByText('mode:demo_unavailable')).toBeVisible())
    expect(screen.getByText(/could not verify your stored demo session/i)).toBeVisible()
    expect(window.sessionStorage.getItem(DEMO_TOKEN_STORAGE_KEY)).toBe('recoverable-token')

    await user.click(screen.getByRole('button', { name: 'Retry demo' }))

    await waitFor(() => expect(screen.getByText('mode:demo')).toBeVisible())
    expect(window.sessionStorage.getItem(DEMO_TOKEN_STORAGE_KEY)).toBe('recoverable-token')
    expect(screen.queryByText('recoverable-token')).not.toBeInTheDocument()
    expect(window.localStorage.length).toBe(0)
    for (const [, init] of fetchMock.mock.calls) {
      expect(init?.method ?? 'GET').toBe('GET')
    }
  })

  it('keeps retry available after repeated transient failures without issuing a session', async () => {
    const user = userEvent.setup()
    window.sessionStorage.setItem(DEMO_TOKEN_STORAGE_KEY, 'recoverable-token')
    const fetchMock = vi.fn<(input: RequestInfo | URL, init?: RequestInit) => Promise<Response>>(
      () =>
        Promise.resolve(jsonResponse({ error: { code: 'demo_unavailable', message: 'No.' } }, 503)),
    )
    vi.stubGlobal('fetch', fetchMock)

    render(
      <AuthProvider env={demoOnlyEnv}>
        <Probe />
      </AuthProvider>,
    )

    await waitFor(() => expect(screen.getByText('mode:demo_unavailable')).toBeVisible())
    await user.click(screen.getByRole('button', { name: 'Retry demo' }))
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2))
    expect(screen.getByText('mode:demo_unavailable')).toBeVisible()
    expect(screen.getByRole('button', { name: 'Retry demo' })).toBeVisible()
    expect(window.sessionStorage.getItem(DEMO_TOKEN_STORAGE_KEY)).toBe('recoverable-token')
    for (const [, init] of fetchMock.mock.calls) {
      expect(init?.method ?? 'GET').toBe('GET')
    }
  })

  it('clears an invalid stored demo token and reports it honestly', async () => {
    window.sessionStorage.setItem(DEMO_TOKEN_STORAGE_KEY, 'expired-token')
    vi.stubGlobal(
      'fetch',
      vi.fn(() => Promise.resolve(jsonResponse({ error: { code: 'demo_unauthorized' } }, 401))),
    )

    render(
      <AuthProvider env={demoOnlyEnv}>
        <Probe />
      </AuthProvider>,
    )

    await waitFor(() => expect(screen.getByText('mode:normal')).toBeVisible())
    expect(screen.getByText(/expired or is no longer valid/i)).toBeVisible()
    expect(window.sessionStorage.getItem(DEMO_TOKEN_STORAGE_KEY)).toBeNull()
  })

  it('stores the demo token in sessionStorage only after successful issuance', async () => {
    const user = userEvent.setup()
    vi.stubGlobal(
      'fetch',
      vi.fn(() =>
        Promise.resolve(
          jsonResponse({
            token: 'issued-demo-token',
            token_type: 'demo',
            expires_at: '2030-01-01T00:00:00+00:00',
            seed_version: 'demo.v1',
            label: 'Synthetic demo — not real data',
          }),
        ),
      ),
    )

    render(
      <AuthProvider env={demoOnlyEnv}>
        <Probe />
      </AuthProvider>,
    )
    await waitFor(() => expect(screen.getByText('status:unauthenticated')).toBeVisible())
    await user.click(screen.getByRole('button', { name: 'Enter demo' }))

    await waitFor(() => expect(screen.getByText('mode:demo')).toBeVisible())
    expect(window.sessionStorage.getItem(DEMO_TOKEN_STORAGE_KEY)).toBe('issued-demo-token')
    expect(window.localStorage.length).toBe(0)
  })
})
