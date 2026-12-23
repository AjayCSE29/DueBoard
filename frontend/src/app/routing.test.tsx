import { QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { RouterProvider, createMemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { ToastProvider } from '../components/ui/toast'
import { AuthContext } from '../features/auth/auth-context'
import { fakeAuth, TEST_USER_ID, TEST_WORKSPACE_ID } from '../test/test-contexts'
import type { AppEnv } from '../lib/env'
import { createQueryClient } from '../lib/query-client'
import { ApiProvider } from './api-provider'
import { appRoutes } from './router'

const env: AppEnv = {
  VITE_API_BASE_URL: 'http://api.test',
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
    expect(screen.getByText(/Student CRUD endpoints are not implemented/i)).toBeVisible()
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
