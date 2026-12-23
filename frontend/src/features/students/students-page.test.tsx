import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState, type ReactNode } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { ToastProvider } from '../../components/ui/toast'
import { WorkspaceContext, type WorkspaceContextValue } from '../../app/workspace-context'
import { ApiProvider } from '../../app/api-provider'
import type { AppEnv } from '../../lib/env'
import {
  fakeAuth,
  fakeWorkspace,
  TEST_DETAIL,
  TEST_WORKSPACE,
  TEST_WORKSPACE_ID,
} from '../../test/test-contexts'
import { AuthContext, type AuthContextValue } from '../auth/auth-context'
import type { Student, StudentStatus } from './contracts'
import { StudentsPage } from './students-page'

const SECOND_WORKSPACE_ID = '55555555-5555-4555-8555-555555555555'
const env: AppEnv = {
  VITE_API_BASE_URL: 'http://api.test',
  VITE_DEMO_ENTRY_ENABLED: true,
  VITE_SUPABASE_URL: 'https://test.supabase.co',
  VITE_SUPABASE_ANON_KEY: 'test-anon-key',
}

interface RequestRecord {
  method: string
  path: string
  body: Record<string, unknown> | null
}

interface MockStudentState {
  students: Student[]
  nextId: number
  listFailures: number
  createFailures: number
  listRequests: URL[]
  mutationRequests: RequestRecord[]
}

function studentId(index: number): string {
  return `90000000-0000-4000-8000-${String(index).padStart(12, '0')}`
}

function makeStudent(
  workspaceId: string,
  index: number,
  overrides: Partial<Student> = {},
): Student {
  return {
    id: studentId(index),
    workspace_id: workspaceId,
    display_name: `Student ${String(index).padStart(2, '0')}`,
    status: 'active',
    contact_phone: null,
    contact_email: null,
    guardian_name: null,
    notes: null,
    archived_at: null,
    created_at: '2026-01-01T00:00:00+00:00',
    updated_at: '2026-01-02T00:00:00+00:00',
    ...overrides,
  }
}

function jsonResponse(payload: unknown, status = 200): Response {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function apiError(message: string, status = 500, code = 'request_failed') {
  return jsonResponse({ error: { code, message } }, status)
}

function mockStudentApi(state: MockStudentState) {
  return vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const method = init?.method ?? 'GET'
    const url = new URL(input instanceof Request ? input.url : input.toString())
    const path = url.pathname
    const body =
      typeof init?.body === 'string' ? (JSON.parse(init.body) as Record<string, unknown>) : null

    const listMatch = path.match(/^\/api\/v1\/workspaces\/([0-9a-f-]+)\/students$/)
    if (listMatch && method === 'GET') {
      state.listRequests.push(url)
      if (state.listFailures > 0) {
        state.listFailures -= 1
        return Promise.resolve(apiError('Student service unavailable.'))
      }
      const workspaceId = listMatch[1] ?? ''
      const status = (url.searchParams.get('status') ?? 'active') as 'active' | 'archived' | 'all'
      const search = (url.searchParams.get('search') ?? '').trim().toLowerCase()
      const page = Number(url.searchParams.get('page') ?? '1')
      const pageSize = Number(url.searchParams.get('page_size') ?? '25')
      const filtered = state.students
        .filter((student) => student.workspace_id === workspaceId)
        .filter((student) => status === 'all' || student.status === status)
        .filter((student) => !search || student.display_name.toLowerCase().includes(search))
        .sort(
          (left, right) =>
            left.display_name.toLowerCase().localeCompare(right.display_name.toLowerCase()) ||
            left.id.localeCompare(right.id),
        )
      const total = filtered.length
      return Promise.resolve(
        jsonResponse({
          students: filtered.slice((page - 1) * pageSize, page * pageSize),
          total,
          page,
          page_size: pageSize,
          total_pages: total === 0 ? 0 : Math.ceil(total / pageSize),
        }),
      )
    }
    if (listMatch && method === 'POST') {
      state.mutationRequests.push({ method, path, body })
      if (state.createFailures > 0) {
        state.createFailures -= 1
        return Promise.resolve(apiError('Temporary student failure.'))
      }
      const displayName = body?.['display_name']
      const created = makeStudent(listMatch[1] ?? '', state.nextId, {
        display_name: typeof displayName === 'string' ? displayName : 'New Student',
        contact_phone: (body?.['contact_phone'] as string | null | undefined) ?? null,
        contact_email: (body?.['contact_email'] as string | null | undefined) ?? null,
        guardian_name: (body?.['guardian_name'] as string | null | undefined) ?? null,
        notes: (body?.['notes'] as string | null | undefined) ?? null,
      })
      state.nextId += 1
      state.students.push(created)
      return Promise.resolve(jsonResponse(created, 201))
    }

    const studentMatch = path.match(/^\/api\/v1\/workspaces\/([0-9a-f-]+)\/students\/([0-9a-f-]+)$/)
    if (studentMatch) {
      const workspaceId = studentMatch[1] ?? ''
      const studentIdValue = studentMatch[2] ?? ''
      const student = state.students.find(
        (item) => item.workspace_id === workspaceId && item.id === studentIdValue,
      )
      if (!student) return Promise.resolve(apiError('Student not found.', 404, 'student_not_found'))
      if (method === 'GET') return Promise.resolve(jsonResponse(student))
      if (method === 'PATCH') {
        state.mutationRequests.push({ method, path, body })
        for (const field of [
          'display_name',
          'contact_phone',
          'contact_email',
          'guardian_name',
          'notes',
        ] as const) {
          if (body && field in body) {
            Object.assign(student, { [field]: body[field] })
          }
        }
        student.updated_at = '2026-02-01T00:00:00+00:00'
        return Promise.resolve(jsonResponse(student))
      }
    }

    const actionMatch = path.match(
      /^\/api\/v1\/workspaces\/([0-9a-f-]+)\/students\/([0-9a-f-]+)\/(archive|restore)$/,
    )
    if (actionMatch && method === 'POST') {
      const workspaceId = actionMatch[1] ?? ''
      const studentIdValue = actionMatch[2] ?? ''
      const action = actionMatch[3]
      const student = state.students.find(
        (item) => item.workspace_id === workspaceId && item.id === studentIdValue,
      )
      if (!student) return Promise.resolve(apiError('Student not found.', 404, 'student_not_found'))
      state.mutationRequests.push({ method, path, body })
      if (action === 'archive') {
        student.status = 'archived'
        student.archived_at = '2026-02-01T00:00:00+00:00'
      } else {
        student.status = 'active'
        student.archived_at = null
      }
      student.updated_at = '2026-02-01T00:00:00+00:00'
      return Promise.resolve(jsonResponse(student))
    }

    return Promise.resolve(apiError('Not found.', 404, 'not_found'))
  })
}

function testQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: false, refetchOnWindowFocus: false },
      mutations: { retry: false },
    },
  })
}

function renderUi(
  ui: ReactNode,
  options: { auth?: AuthContextValue | undefined; state?: MockStudentState | undefined } = {},
) {
  const state: MockStudentState = options.state ?? {
    students: [],
    nextId: 1,
    listFailures: 0,
    createFailures: 0,
    listRequests: [],
    mutationRequests: [],
  }
  const fetchMock = mockStudentApi(state)
  vi.stubGlobal('fetch', fetchMock)
  const queryClient = testQueryClient()
  const auth = options.auth ?? fakeAuth()
  const view = render(
    <ToastProvider>
      <QueryClientProvider client={queryClient}>
        <AuthContext.Provider value={auth}>
          <ApiProvider env={env}>{ui}</ApiProvider>
        </AuthContext.Provider>
      </QueryClientProvider>
    </ToastProvider>,
  )
  return { state, fetchMock, queryClient, view }
}

function workspaceValue(
  id: string,
  name: string,
  role: WorkspaceContextValue['role'] = 'owner',
): WorkspaceContextValue {
  const summary = { ...TEST_WORKSPACE, id, name, role: role ?? 'owner' }
  return fakeWorkspace({
    selectedWorkspaceId: id,
    selectedWorkspace: summary,
    detail: { ...TEST_DETAIL, ...summary },
    role,
    workspaces: [summary],
  })
}

function renderStudents(
  options: {
    auth?: AuthContextValue | undefined
    state?: MockStudentState | undefined
    workspace?: WorkspaceContextValue | undefined
  } = {},
) {
  const workspace =
    options.workspace ?? workspaceValue(TEST_WORKSPACE_ID, 'Demo Tutoring Workspace')
  return renderUi(
    <WorkspaceContext.Provider value={workspace}>
      <StudentsPage />
    </WorkspaceContext.Provider>,
    { auth: options.auth, state: options.state },
  )
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('StudentsPage', () => {
  it('shows loading, then the active list and hides archived records', async () => {
    const state: MockStudentState = {
      students: [
        makeStudent(TEST_WORKSPACE_ID, 1, { display_name: 'Aarav Sharma' }),
        makeStudent(TEST_WORKSPACE_ID, 2, {
          display_name: 'Archived Student',
          status: 'archived' as StudentStatus,
          archived_at: '2026-02-01T00:00:00+00:00',
        }),
      ],
      nextId: 10,
      listFailures: 0,
      createFailures: 0,
      listRequests: [],
      mutationRequests: [],
    }
    renderStudents({ state })

    expect(screen.getByLabelText('Loading students')).toBeVisible()
    expect(await screen.findByText('Aarav Sharma')).toBeVisible()
    expect(screen.queryByText('Archived Student')).not.toBeInTheDocument()
  })

  it('shows an empty state when no active students exist', async () => {
    renderStudents()

    expect(await screen.findByText('No students yet')).toBeVisible()
    expect(screen.getAllByRole('button', { name: 'Add student' }).length).toBeGreaterThan(0)
  })

  it('searches, filters and paginates with backend query parameters', async () => {
    const user = userEvent.setup()
    const state: MockStudentState = {
      students: [
        ...Array.from({ length: 30 }, (_, index) => makeStudent(TEST_WORKSPACE_ID, index + 1)),
        makeStudent(TEST_WORKSPACE_ID, 50, {
          display_name: 'Archived Student',
          status: 'archived' as StudentStatus,
          archived_at: '2026-02-01T00:00:00+00:00',
        }),
      ],
      nextId: 100,
      listFailures: 0,
      createFailures: 0,
      listRequests: [],
      mutationRequests: [],
    }
    renderStudents({ state })

    await screen.findByText('Student 01')
    expect(screen.queryByText('Student 26')).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Next' }))
    expect(await screen.findByText('Student 26')).toBeVisible()
    expect(state.listRequests.at(-1)?.searchParams.get('page')).toBe('2')

    await user.type(screen.getByLabelText('Search students'), '  Student 30  ')
    await user.click(screen.getByRole('button', { name: 'Search' }))
    expect(await screen.findByText('Student 30')).toBeVisible()
    expect(screen.queryByText('Student 01')).not.toBeInTheDocument()
    expect(screen.getByText('Showing 1–1 of 1')).toBeVisible()
    expect(state.listRequests.at(-1)?.searchParams.get('search')).toBe('Student 30')
    expect(state.listRequests.at(-1)?.searchParams.get('page')).toBe('1')

    await user.click(screen.getByRole('button', { name: 'Clear' }))
    expect(await screen.findByText('Student 01')).toBeVisible()
    await user.selectOptions(screen.getByLabelText('Status'), 'archived')
    expect(await screen.findByText('Archived Student')).toBeVisible()
    expect(screen.queryByText('Student 01')).not.toBeInTheDocument()
    expect(state.listRequests.at(-1)?.searchParams.get('status')).toBe('archived')
    expect(state.listRequests.at(-1)?.searchParams.get('page')).toBe('1')
  })

  it('shows a no-results state and can clear filters', async () => {
    const user = userEvent.setup()
    const state: MockStudentState = {
      students: [makeStudent(TEST_WORKSPACE_ID, 1, { display_name: 'Aarav Sharma' })],
      nextId: 2,
      listFailures: 0,
      createFailures: 0,
      listRequests: [],
      mutationRequests: [],
    }
    renderStudents({ state })

    await screen.findByText('Aarav Sharma')
    await user.type(screen.getByLabelText('Search students'), 'missing')
    await user.click(screen.getByRole('button', { name: 'Search' }))
    expect(await screen.findByText('No students match these filters')).toBeVisible()
    await user.click(screen.getByRole('button', { name: 'Clear filters' }))
    expect(await screen.findByText('Aarav Sharma')).toBeVisible()
  })

  it('creates a student with validated, trimmed fields', async () => {
    const user = userEvent.setup()
    const state: MockStudentState = {
      students: [],
      nextId: 1,
      listFailures: 0,
      createFailures: 0,
      listRequests: [],
      mutationRequests: [],
    }
    renderStudents({ state })

    await user.click((await screen.findAllByRole('button', { name: 'Add student' }))[0]!)
    expect(screen.getByRole('heading', { name: 'Add student' })).toBeVisible()
    await user.click(screen.getByRole('button', { name: 'Save student' }))
    expect(await screen.findByText('Display name is required.')).toBeVisible()

    await user.type(screen.getByLabelText('Display name'), '  New Student  ')
    await user.type(screen.getByLabelText('Phone'), '+++')
    await user.click(screen.getByRole('button', { name: 'Save student' }))
    expect(await screen.findByText('Enter a valid phone number.')).toBeVisible()

    await user.clear(screen.getByLabelText('Phone'))
    await user.type(screen.getByLabelText('Phone'), '+91 98765 43210')
    await user.type(screen.getByLabelText('Email'), 'new@example.test')
    await user.type(screen.getByLabelText('Guardian name'), '  Guardian  ')
    await user.type(screen.getByLabelText('Notes'), '  Note  ')
    await user.click(screen.getByRole('button', { name: 'Save student' }))

    expect(await screen.findByText('Student added')).toBeVisible()
    expect(await screen.findByText('New Student')).toBeVisible()
    expect(state.mutationRequests[0]?.body).toEqual({
      display_name: 'New Student',
      contact_phone: '+91 98765 43210',
      contact_email: 'new@example.test',
      guardian_name: 'Guardian',
      notes: 'Note',
    })
  })

  it('shows a safe server error and keeps the add dialog open', async () => {
    const user = userEvent.setup()
    const state: MockStudentState = {
      students: [],
      nextId: 1,
      listFailures: 0,
      createFailures: 1,
      listRequests: [],
      mutationRequests: [],
    }
    renderStudents({ state })

    await user.click((await screen.findAllByRole('button', { name: 'Add student' }))[0]!)
    await user.type(screen.getByLabelText('Display name'), 'Failure Student')
    await user.click(screen.getByRole('button', { name: 'Save student' }))

    expect((await screen.findAllByText('Temporary student failure.')).length).toBeGreaterThan(0)
    expect(screen.getByRole('heading', { name: 'Add student' })).toBeVisible()
  })

  it('edits a student and clears an optional field with an explicit null patch', async () => {
    const user = userEvent.setup()
    const student = makeStudent(TEST_WORKSPACE_ID, 1, {
      display_name: 'Aarav Sharma',
      contact_phone: '+91 98765 43210',
      contact_email: 'aarav@example.test',
      guardian_name: 'Guardian',
      notes: 'Note',
    })
    const state: MockStudentState = {
      students: [student],
      nextId: 2,
      listFailures: 0,
      createFailures: 0,
      listRequests: [],
      mutationRequests: [],
    }
    renderStudents({ state })

    await user.click(await screen.findByRole('button', { name: 'Edit Aarav Sharma' }))
    expect(screen.getByRole('heading', { name: 'Edit student' })).toBeVisible()
    expect(screen.getByLabelText('Phone')).toHaveValue('+91 98765 43210')
    await user.clear(screen.getByLabelText('Display name'))
    await user.type(screen.getByLabelText('Display name'), 'Aarav Updated')
    await user.clear(screen.getByLabelText('Phone'))
    await user.click(screen.getByRole('button', { name: 'Save student' }))

    expect(await screen.findByText('Student updated')).toBeVisible()
    expect(state.mutationRequests[0]?.body).toEqual({
      display_name: 'Aarav Updated',
      contact_phone: null,
    })
    expect(await screen.findByText('Aarav Updated')).toBeVisible()
  })

  it('views details, archives with confirmation, and restores from the archived list', async () => {
    const user = userEvent.setup()
    const student = makeStudent(TEST_WORKSPACE_ID, 1, {
      display_name: 'Aarav Sharma',
      contact_phone: '+91 98765 43210',
      contact_email: 'aarav@example.test',
    })
    const state: MockStudentState = {
      students: [student],
      nextId: 2,
      listFailures: 0,
      createFailures: 0,
      listRequests: [],
      mutationRequests: [],
    }
    renderStudents({ state })

    await user.click(await screen.findByRole('button', { name: 'View details for Aarav Sharma' }))
    const details = await screen.findByRole('dialog', { name: 'Aarav Sharma' })
    expect(within(details).getByText('+91 98765 43210')).toBeVisible()
    expect(within(details).getByText('aarav@example.test')).toBeVisible()

    await user.click(within(details).getByRole('button', { name: 'Archive' }))
    const confirmation = await screen.findByRole('dialog', { name: 'Archive student?' })
    expect(within(confirmation).getByText(/preserved/i)).toBeVisible()
    await user.click(within(confirmation).getByRole('button', { name: 'Archive student' }))

    expect(await screen.findByText('Student archived')).toBeVisible()
    expect(await screen.findByText('No students yet')).toBeVisible()

    await user.selectOptions(screen.getByLabelText('Status'), 'archived')
    expect(await screen.findByText('Aarav Sharma')).toBeVisible()
    await user.click(screen.getByRole('button', { name: 'Restore Aarav Sharma' }))
    expect(await screen.findByText('Student restored')).toBeVisible()
    expect(await screen.findByText('No students match these filters')).toBeVisible()
  })

  it('gives viewers read-only access without mutation controls', async () => {
    const state: MockStudentState = {
      students: [makeStudent(TEST_WORKSPACE_ID, 1)],
      nextId: 2,
      listFailures: 0,
      createFailures: 0,
      listRequests: [],
      mutationRequests: [],
    }
    renderStudents({ state, workspace: workspaceValue(TEST_WORKSPACE_ID, 'Read Only', 'viewer') })

    expect(await screen.findByText('Student 01')).toBeVisible()
    expect(screen.queryByRole('button', { name: 'Add student' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Edit / })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Archive / })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Restore / })).not.toBeInTheDocument()
    expect(screen.getByText(/cannot create, edit, archive or restore/i)).toBeVisible()
    expect(screen.getByRole('button', { name: 'View details for Student 01' })).toBeVisible()
  })

  it.each(['owner', 'admin', 'tutor'] as const)('gives %s role mutation controls', async (role) => {
    const state: MockStudentState = {
      students: [makeStudent(TEST_WORKSPACE_ID, 1)],
      nextId: 2,
      listFailures: 0,
      createFailures: 0,
      listRequests: [],
      mutationRequests: [],
    }
    renderStudents({ state, workspace: workspaceValue(TEST_WORKSPACE_ID, role, role) })

    expect(await screen.findByText('Student 01')).toBeVisible()
    expect(screen.getByRole('button', { name: 'Add student' })).toBeVisible()
    expect(screen.getByRole('button', { name: 'Edit Student 01' })).toBeVisible()
    expect(screen.getByRole('button', { name: 'Archive Student 01' })).toBeVisible()
  })

  it('loads isolated records when the selected workspace changes', async () => {
    const user = userEvent.setup()
    const state: MockStudentState = {
      students: [
        makeStudent(TEST_WORKSPACE_ID, 1, { display_name: 'Workspace A Student' }),
        makeStudent(SECOND_WORKSPACE_ID, 2, { display_name: 'Workspace B Student' }),
      ],
      nextId: 3,
      listFailures: 0,
      createFailures: 0,
      listRequests: [],
      mutationRequests: [],
    }
    const first = workspaceValue(TEST_WORKSPACE_ID, 'Workspace A')
    const second = workspaceValue(SECOND_WORKSPACE_ID, 'Workspace B')

    function Harness() {
      const [selected, setSelected] = useState(first)
      return (
        <WorkspaceContext.Provider value={selected}>
          <button type="button" onClick={() => setSelected(second)}>
            Switch workspace
          </button>
          <StudentsPage />
        </WorkspaceContext.Provider>
      )
    }

    renderUi(<Harness />, { state })
    expect(await screen.findByText('Workspace A Student')).toBeVisible()
    await user.click(screen.getByRole('button', { name: 'Switch workspace' }))
    expect(screen.queryByText('Workspace A Student')).not.toBeInTheDocument()
    expect(await screen.findByText('Workspace B Student')).toBeVisible()
    expect(state.listRequests.some((url) => url.pathname.includes(SECOND_WORKSPACE_ID))).toBe(true)
  })

  it('shows a retryable error when the student list request fails', async () => {
    const user = userEvent.setup()
    const state: MockStudentState = {
      students: [makeStudent(TEST_WORKSPACE_ID, 1, { display_name: 'Recovered Student' })],
      nextId: 2,
      listFailures: 1,
      createFailures: 0,
      listRequests: [],
      mutationRequests: [],
    }
    renderStudents({ state })

    expect(await screen.findByText('Could not load students')).toBeVisible()
    await user.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByText('Recovered Student')).toBeVisible()
  })

  it('shows an honest demo notice and never requests student APIs', async () => {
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
    const { fetchMock } = renderStudents({ auth: demo })

    expect(await screen.findByText('Student management is unavailable in demo mode')).toBeVisible()
    expect(fetchMock).not.toHaveBeenCalled()
  })
})
