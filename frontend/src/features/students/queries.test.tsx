import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { ApiContext } from '../../app/api-context'
import { fakeAuth, TEST_WORKSPACE_ID } from '../../test/test-contexts'
import { ApiClient } from '../../lib/api-client'
import { AuthContext, type AuthContextValue } from '../auth/auth-context'
import type { Student, StudentListParams } from './contracts'
import { studentKeys, useCreateStudentMutation, useStudentQuery, useStudentsQuery } from './queries'

const STUDENT: Student = {
  id: '88888888-8888-4888-8888-888888888888',
  workspace_id: TEST_WORKSPACE_ID,
  display_name: 'Aarav Sharma',
  status: 'active',
  contact_phone: '+91 98765 43210',
  contact_email: 'aarav@example.test',
  guardian_name: 'Guardian',
  notes: null,
  archived_at: null,
  created_at: '2026-01-01T00:00:00+00:00',
  updated_at: '2026-01-02T00:00:00+00:00',
}

const LIST = {
  students: [STUDENT],
  total: 1,
  page: 1,
  page_size: 25,
  total_pages: 1,
}

const PARAMS: StudentListParams = {
  search: 'Aarav',
  status: 'active',
  page: 1,
  pageSize: 25,
}

function jsonResponse(payload: unknown, status = 200): Response {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function Providers({
  children,
  auth = fakeAuth(),
  queryClient,
}: {
  children: React.ReactNode
  auth?: AuthContextValue
  queryClient: QueryClient
}) {
  const api = new ApiClient({
    baseUrl: 'http://api.test',
    getCredential: auth.getCredential,
  })
  return (
    <AuthContext.Provider value={auth}>
      <ApiContext.Provider value={api}>
        <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
      </ApiContext.Provider>
    </AuthContext.Provider>
  )
}

function queryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
}

function ListProbe({
  workspaceId,
  params,
}: {
  workspaceId: string | null
  params: StudentListParams
}) {
  const query = useStudentsQuery(workspaceId, params)
  if (query.isLoading) return <p>loading</p>
  if (query.isError) return <p>error:{String(query.error)}</p>
  return <p>{query.data?.students.map((student) => student.display_name).join(',')}</p>
}

function DetailProbe({ workspaceId, studentId }: { workspaceId: string; studentId: string }) {
  const query = useStudentQuery(workspaceId, studentId)
  if (query.isLoading) return <p>loading detail</p>
  return <p>{query.data?.display_name ?? 'missing'}</p>
}

function CreateProbe({ workspaceId }: { workspaceId: string }) {
  const mutation = useCreateStudentMutation(workspaceId)
  return (
    <button
      type="button"
      onClick={() =>
        void mutation.mutateAsync({
          display_name: 'New Student',
          contact_phone: null,
          contact_email: null,
          guardian_name: null,
          notes: null,
        })
      }
    >
      Create
    </button>
  )
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('student queries', () => {
  it('uses workspace-aware keys and sends list filters to the real endpoint', async () => {
    let requested = ''
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL) => {
        requested = input instanceof Request ? input.url : input.toString()
        return Promise.resolve(jsonResponse(LIST))
      }),
    )
    const client = queryClient()
    render(
      <Providers queryClient={client}>
        <ListProbe workspaceId={TEST_WORKSPACE_ID} params={PARAMS} />
      </Providers>,
    )

    expect(await screen.findByText('Aarav Sharma')).toBeVisible()
    const url = new URL(requested)
    expect(url.pathname).toBe(`/api/v1/workspaces/${TEST_WORKSPACE_ID}/students`)
    expect(url.searchParams.get('search')).toBe('Aarav')
    expect(url.searchParams.get('status')).toBe('active')
    expect(url.searchParams.get('page')).toBe('1')
    expect(url.searchParams.get('page_size')).toBe('25')
    expect(studentKeys.list(TEST_WORKSPACE_ID, PARAMS)).toContain(TEST_WORKSPACE_ID)
    expect(studentKeys.list(TEST_WORKSPACE_ID, PARAMS)).toContain('Aarav')
  })

  it('does not query without a workspace or in demo mode', async () => {
    const fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
    const first = queryClient()
    const { unmount } = render(
      <Providers queryClient={first}>
        <ListProbe workspaceId={null} params={PARAMS} />
      </Providers>,
    )
    await new Promise((resolve) => setTimeout(resolve, 20))
    expect(fetchMock).not.toHaveBeenCalled()
    unmount()

    const demo = fakeAuth({
      mode: 'demo',
      status: 'demo',
      session: null,
      user: null,
      demo: {
        expiresAt: '2030-01-01T00:00:00+00:00',
        seedVersion: 'demo.v1',
        label: 'Synthetic demo — not real data',
      },
    })
    render(
      <Providers queryClient={queryClient()} auth={demo}>
        <ListProbe workspaceId={TEST_WORKSPACE_ID} params={PARAMS} />
      </Providers>,
    )
    await new Promise((resolve) => setTimeout(resolve, 20))
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('fetches an individual student by workspace-scoped path', async () => {
    let requested = ''
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL) => {
        requested = input instanceof Request ? input.url : input.toString()
        return Promise.resolve(jsonResponse(STUDENT))
      }),
    )
    render(
      <Providers queryClient={queryClient()}>
        <DetailProbe workspaceId={TEST_WORKSPACE_ID} studentId={STUDENT.id} />
      </Providers>,
    )

    expect(await screen.findByText('Aarav Sharma')).toBeVisible()
    expect(new URL(requested).pathname).toBe(
      `/api/v1/workspaces/${TEST_WORKSPACE_ID}/students/${STUDENT.id}`,
    )
  })

  it('invalidates workspace student lists after a successful create', async () => {
    const user = userEvent.setup()
    vi.stubGlobal(
      'fetch',
      vi.fn(() => Promise.resolve(jsonResponse({ ...STUDENT, display_name: 'New Student' }, 201))),
    )
    const client = queryClient()
    const invalidate = vi.spyOn(client, 'invalidateQueries')
    render(
      <Providers queryClient={client}>
        <CreateProbe workspaceId={TEST_WORKSPACE_ID} />
      </Providers>,
    )

    await user.click(screen.getByRole('button', { name: 'Create' }))
    await waitFor(() =>
      expect(invalidate).toHaveBeenCalledWith({
        queryKey: studentKeys.lists(TEST_WORKSPACE_ID),
      }),
    )
  })

  it('propagates API errors from the list query', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(() =>
        Promise.resolve(jsonResponse({ error: { code: 'forbidden', message: 'No access.' } }, 403)),
      ),
    )
    render(
      <Providers queryClient={queryClient()}>
        <ListProbe workspaceId={TEST_WORKSPACE_ID} params={PARAMS} />
      </Providers>,
    )

    expect(await screen.findByText(/error:/)).toBeVisible()
  })
})
