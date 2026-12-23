import { QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { RouterProvider, createMemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { ToastProvider } from '../components/ui/toast'
import { AuthContext } from '../features/auth/auth-context'
import { fakeAuth, TEST_USER_ID, TEST_WORKSPACE_ID } from '../test/test-contexts'
import type { AppEnv } from '../lib/env'
import { createQueryClient } from '../lib/query-client'
import { ApiProvider } from './api-provider'
import { ApiError } from '../lib/api-client'
import { DemoStorageUnavailableError } from '../lib/demo-session'
import { appRoutes } from './router'

const env: AppEnv = {
  VITE_API_BASE_URL: 'http://api.test',
  VITE_DEMO_ENTRY_ENABLED: true,
  VITE_SUPABASE_URL: 'https://test.supabase.co',
  VITE_SUPABASE_ANON_KEY: 'test-anon-key',
}

function jsonResponse(payload: unknown, status = 200): Response {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function mockApi(
  options: {
    role?: 'owner' | 'admin' | 'tutor' | 'viewer'
    workspaces?: boolean
    members?: boolean
  } = {},
) {
  const role = options.role ?? 'owner'
  const hasWorkspace = options.workspaces ?? true
  const fetchMock = vi.fn((input: RequestInfo | URL) => {
    const url = input instanceof Request ? input.url : String(input)
    if (url.endsWith('/api/v1/me')) return Promise.resolve(jsonResponse({ user_id: TEST_USER_ID }))
    if (url.endsWith('/api/v1/me/workspaces')) {
      return Promise.resolve(
        jsonResponse({
          workspaces: hasWorkspace
            ? [
                {
                  id: TEST_WORKSPACE_ID,
                  name: 'Demo Tutoring Workspace',
                  role,
                  timezone: 'Asia/Kolkata',
                  currency: 'INR',
                  is_demo: false,
                },
              ]
            : [],
        }),
      )
    }
    if (url.endsWith(`/api/v1/workspaces/${TEST_WORKSPACE_ID}`)) {
      return Promise.resolve(
        jsonResponse({
          id: TEST_WORKSPACE_ID,
          name: 'Demo Tutoring Workspace',
          role,
          timezone: 'Asia/Kolkata',
          currency: 'INR',
          is_demo: false,
          created_at: '2026-01-01T00:00:00+00:00',
        }),
      )
    }
    if (new URL(url).pathname === `/api/v1/workspaces/${TEST_WORKSPACE_ID}/students`) {
      return Promise.resolve(
        jsonResponse({
          students: [
            {
              id: '88888888-8888-4888-8888-888888888888',
              workspace_id: TEST_WORKSPACE_ID,
              display_name: 'Test Student A',
              status: 'active',
              contact_phone: null,
              contact_email: null,
              guardian_name: null,
              notes: null,
              archived_at: null,
              created_at: '2026-01-01T00:00:00+00:00',
              updated_at: '2026-01-01T00:00:00+00:00',
            },
          ],
          total: 1,
          page: 1,
          page_size: 25,
          total_pages: 1,
        }),
      )
    }
    if (url.endsWith(`/api/v1/workspaces/${TEST_WORKSPACE_ID}/members`)) {
      return Promise.resolve(
        jsonResponse({
          members: [
            {
              id: '33333333-3333-4333-8333-333333333333',
              user_id: TEST_USER_ID,
              role,
              created_at: '2026-01-01T00:00:00+00:00',
            },
          ],
        }),
      )
    }
    return Promise.resolve(
      jsonResponse({ error: { code: 'not_found', message: 'Not found.' } }, 404),
    )
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function renderAuthenticated(initialEntry: string, role: 'owner' | 'admin' | 'tutor' | 'viewer') {
  const fetchMock = mockApi({ role })
  const router = createMemoryRouter(appRoutes, { initialEntries: [initialEntry] })
  const queryClient = createQueryClient()
  const view = render(
    <ToastProvider>
      <QueryClientProvider client={queryClient}>
        <AuthContext.Provider value={fakeAuth()}>
          <ApiProvider env={env}>
            <RouterProvider router={router} />
          </ApiProvider>
        </AuthContext.Provider>
      </QueryClientProvider>
    </ToastProvider>,
  )
  return { fetchMock, view, router }
}

function renderWithAuth(initialEntry: string, auth: ReturnType<typeof fakeAuth>) {
  const router = createMemoryRouter(appRoutes, { initialEntries: [initialEntry] })
  const queryClient = createQueryClient()
  return render(
    <ToastProvider>
      <QueryClientProvider client={queryClient}>
        <AuthContext.Provider value={auth}>
          <ApiProvider env={env}>
            <RouterProvider router={router} />
          </ApiProvider>
        </AuthContext.Provider>
      </QueryClientProvider>
    </ToastProvider>,
  )
}

function demoAuth(overrides: Parameters<typeof fakeAuth>[0] = {}) {
  return fakeAuth({
    mode: 'demo',
    status: 'demo',
    session: null,
    user: null,
    demo: {
      expiresAt: '2030-01-01T00:00:00+00:00',
      seedVersion: 'demo.v1',
      label: 'Synthetic demo — not real data',
    },
    getCredential: () => Promise.resolve({ type: 'demo', token: 'demo-token' }),
    ...overrides,
  })
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('application routing', () => {
  it('redirects unauthenticated protected routes to sign-in', async () => {
    const router = createMemoryRouter(appRoutes, { initialEntries: ['/overview'] })
    render(
      <AuthContext.Provider
        value={fakeAuth({ status: 'unauthenticated', session: null, user: null })}
      >
        <RouterProvider router={router} />
      </AuthContext.Provider>,
    )
    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument()
    expect(screen.getByText(/Synthetic demo entry/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Try synthetic demo/i })).toBeInTheDocument()
  })

  it('shows an authentication loading state', () => {
    const router = createMemoryRouter(appRoutes, { initialEntries: ['/overview'] })
    render(
      <AuthContext.Provider value={fakeAuth({ status: 'loading', session: null, user: null })}>
        <RouterProvider router={router} />
      </AuthContext.Provider>,
    )
    expect(screen.getByText('Checking your session')).toBeInTheDocument()
  })

  it('renders a not-found screen for unknown routes', () => {
    const router = createMemoryRouter(appRoutes, { initialEntries: ['/missing-page'] })
    render(<RouterProvider router={router} />)
    expect(screen.getByRole('heading', { name: 'Page not found' })).toBeInTheDocument()
  })

  it('resolves the root to an authenticated overview with real identity only', async () => {
    renderAuthenticated('/', 'owner')

    expect(await screen.findByRole('heading', { name: 'Demo Tutoring Workspace' })).toBeVisible()
    expect(screen.getByText('Asia/Kolkata')).toBeVisible()
    expect(screen.getByText(/Financial overview is not connected/i)).toBeVisible()
    expect(screen.queryByText(/\u20B9/)).not.toBeInTheDocument()
  })

  it('navigates between application routes', async () => {
    const user = userEvent.setup()
    renderAuthenticated('/overview', 'owner')

    await screen.findByRole('heading', { name: 'Demo Tutoring Workspace' })
    await user.click(
      within(screen.getByRole('navigation', { name: 'Primary' })).getByRole('link', {
        name: 'Students',
      }),
    )

    expect(await screen.findByRole('heading', { name: 'Students' })).toBeVisible()
    expect(await screen.findByText('Test Student A')).toBeVisible()
  })

  it('shows workspace creation when the user has no workspace', async () => {
    const router = createMemoryRouter(appRoutes, { initialEntries: ['/overview'] })
    mockApi({ role: 'owner', workspaces: false })
    render(
      <ToastProvider>
        <QueryClientProvider client={createQueryClient()}>
          <AuthContext.Provider value={fakeAuth()}>
            <ApiProvider env={env}>
              <RouterProvider router={router} />
            </ApiProvider>
          </AuthContext.Provider>
        </QueryClientProvider>
      </ToastProvider>,
    )

    expect(
      await screen.findByRole('heading', { name: 'Create your first workspace' }),
    ).toBeVisible()
    expect(screen.getByLabelText('Workspace name')).toBeVisible()
  })

  it('gives admins a read-only member list without management controls', async () => {
    renderAuthenticated('/settings', 'admin')

    expect(await screen.findByText(/Read-only member visibility/)).toBeVisible()
    expect(screen.getByText(/Admins may read the member list/i)).toBeVisible()
    expect(screen.queryByRole('heading', { name: 'Add an existing user' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Add member' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Update' })).not.toBeInTheDocument()
  })

  it('gives owners member management controls', async () => {
    renderAuthenticated('/settings', 'owner')

    expect(await screen.findByRole('heading', { name: 'Add an existing user' })).toBeVisible()
    expect(screen.getByRole('button', { name: 'Add member' })).toBeVisible()
    expect(await screen.findByRole('button', { name: 'Update' })).toBeVisible()
  })

  it('does not expose the member list to tutors', async () => {
    const { fetchMock } = renderAuthenticated('/settings', 'tutor')

    expect(await screen.findByText('Member list restricted')).toBeVisible()
    expect(screen.queryByRole('heading', { name: 'Add an existing user' })).not.toBeInTheDocument()
    const memberCalls = fetchMock.mock.calls.filter(([input]) => {
      const url = input instanceof Request ? input.url : String(input)
      return url.endsWith('/members')
    })
    expect(memberCalls).toHaveLength(0)
  })
})

describe('synthetic demo shell', () => {
  it('shows the persistent synthetic banner and no fabricated financial data', async () => {
    renderWithAuth('/overview', demoAuth())

    const banner = await screen.findByRole('region', { name: 'Synthetic demo session' })
    expect(within(banner).getByText('Synthetic demo — not real data')).toBeVisible()
    expect(within(banner).getByRole('button', { name: 'Reset demo' })).toBeVisible()
    expect(within(banner).getByRole('button', { name: 'Exit demo' })).toBeVisible()
    expect(screen.getByRole('heading', { name: 'Demo workspace' })).toBeVisible()
    expect(screen.getByText(/Business-data APIs are not implemented/i)).toBeVisible()
    expect(screen.queryByText(/\u20B9/)).not.toBeInTheDocument()
    expect(screen.getAllByText('Synthetic demo workspace').length).toBeGreaterThan(0)
  })

  it('reuses the feature shell and marks demo data as unavailable', async () => {
    const user = userEvent.setup()
    renderWithAuth('/overview', demoAuth())

    await user.click(
      within(screen.getByRole('navigation', { name: 'Primary' })).getByRole('link', {
        name: 'Students',
      }),
    )

    expect(await screen.findByRole('heading', { name: 'Students' })).toBeVisible()
    expect(screen.getAllByText('Synthetic demo').length).toBeGreaterThan(0)
    expect(screen.getByText(/Student management is unavailable in demo mode/i)).toBeVisible()
  })

  it('does not expose member administration in demo settings', async () => {
    renderWithAuth('/settings', demoAuth())

    expect(await screen.findByText('No member or workspace administration')).toBeVisible()
    expect(screen.queryByText('Members')).not.toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Add an existing user' })).not.toBeInTheDocument()
  })

  it('invokes reset and exit without using normal auth methods', async () => {
    const user = userEvent.setup()
    const resetDemo = vi.fn(() => Promise.resolve())
    const exitDemo = vi.fn(() => Promise.resolve({ confirmed: true }))
    renderWithAuth('/overview', demoAuth({ resetDemo, exitDemo }))

    const banner = await screen.findByRole('region', { name: 'Synthetic demo session' })
    await user.click(within(banner).getByRole('button', { name: 'Reset demo' }))
    await waitFor(() => expect(resetDemo).toHaveBeenCalledOnce())

    await user.click(within(banner).getByRole('button', { name: 'Exit demo' }))
    await waitFor(() => expect(exitDemo).toHaveBeenCalledOnce())
  })
})

describe('demo entry errors', () => {
  it.each([
    [503, /not available right now/i],
    [429, /too many demo sessions/i],
  ])('renders a safe message for HTTP %i', async (status, expected) => {
    const user = userEvent.setup()
    const enterDemo = vi.fn(() =>
      Promise.reject(new ApiError(status, 'demo_error', 'Internal demo error')),
    )
    const router = createMemoryRouter(appRoutes, { initialEntries: ['/sign-in'] })
    render(
      <AuthContext.Provider
        value={fakeAuth({
          mode: 'normal',
          status: 'unauthenticated',
          session: null,
          user: null,
          demoEntryEnabled: true,
          enterDemo,
        })}
      >
        <RouterProvider router={router} />
      </AuthContext.Provider>,
    )

    await user.click(await screen.findByRole('button', { name: /Try synthetic demo/i }))

    expect(await screen.findByRole('alert')).toHaveTextContent(expected)
    expect(screen.queryByText('Internal demo error')).not.toBeInTheDocument()
  })

  it('shows retryable verification-unavailable state without issuing a new demo', async () => {
    const user = userEvent.setup()
    const retryDemoRestore = vi.fn(() => Promise.resolve())
    const router = createMemoryRouter(appRoutes, { initialEntries: ['/sign-in'] })
    render(
      <AuthContext.Provider
        value={fakeAuth({
          mode: 'demo_unavailable',
          status: 'demo_unavailable',
          session: null,
          user: null,
          demoEntryEnabled: true,
          normalAuthConfigured: false,
          demoNotice:
            'We could not verify your stored demo session. The session may still be valid; retry verification when the backend is available.',
          retryDemoRestore,
        })}
      >
        <RouterProvider router={router} />
      </AuthContext.Provider>,
    )

    expect(await screen.findByText('Demo session verification unavailable')).toBeVisible()
    expect(screen.getByText(/could not verify your stored demo session/i)).toBeVisible()
    expect(screen.queryByRole('button', { name: /Try synthetic demo/i })).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Retry verification' }))
    expect(retryDemoRestore).toHaveBeenCalledOnce()
  })

  it('shows an actionable message when browser storage is unavailable', async () => {
    const user = userEvent.setup()
    const enterDemo = vi.fn(() => Promise.reject(new DemoStorageUnavailableError()))
    const router = createMemoryRouter(appRoutes, { initialEntries: ['/sign-in'] })
    render(
      <AuthContext.Provider
        value={fakeAuth({
          status: 'unauthenticated',
          session: null,
          user: null,
          demoEntryEnabled: true,
          enterDemo,
        })}
      >
        <RouterProvider router={router} />
      </AuthContext.Provider>,
    )

    await user.click(await screen.findByRole('button', { name: /Try synthetic demo/i }))

    expect(await screen.findByRole('alert')).toHaveTextContent(/session storage is unavailable/i)
  })

  it('shows an honest disabled state when the frontend entry hint is off', async () => {
    const router = createMemoryRouter(appRoutes, { initialEntries: ['/sign-in'] })
    render(
      <AuthContext.Provider
        value={fakeAuth({
          status: 'unauthenticated',
          session: null,
          user: null,
          demoEntryEnabled: false,
        })}
      >
        <RouterProvider router={router} />
      </AuthContext.Provider>,
    )

    expect(await screen.findByText(/Synthetic demo entry is disabled/i)).toBeVisible()
    expect(screen.queryByRole('button', { name: /Try synthetic demo/i })).not.toBeInTheDocument()
  })
})
