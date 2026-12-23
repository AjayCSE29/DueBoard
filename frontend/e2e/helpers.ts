import type { Page } from '@playwright/test'

export const USER_ID = '22222222-2222-4222-8222-222222222222'
export const WORKSPACE_ID = '11111111-1111-4111-8111-111111111111'
export const SECOND_WORKSPACE_ID = '55555555-5555-4555-8555-555555555555'
export const MEMBER_ID = '33333333-3333-4333-8333-333333333333'

type Role = 'owner' | 'admin' | 'tutor' | 'viewer'

interface WorkspaceRecord {
  id: string
  name: string
  role: Role
  timezone: string
  currency: string
  is_demo: boolean
  created_at: string
}

function base64Url(value: string): string {
  return Buffer.from(value).toString('base64url')
}

function accessToken(): string {
  const payload = {
    sub: USER_ID,
    aud: 'authenticated',
    role: 'authenticated',
    exp: Math.floor(Date.now() / 1000) + 3600,
    iat: Math.floor(Date.now() / 1000),
  }
  return `${base64Url(JSON.stringify({ alg: 'none', typ: 'JWT' }))}.${base64Url(
    JSON.stringify(payload),
  )}.e2e-signature`
}

export async function seedSession(page: Page): Promise<void> {
  const now = Math.floor(Date.now() / 1000)
  const session = {
    access_token: accessToken(),
    token_type: 'bearer',
    expires_in: 3600,
    expires_at: now + 3600,
    refresh_token: 'e2e-refresh-token',
    user: {
      id: USER_ID,
      aud: 'authenticated',
      role: 'authenticated',
      email: 'owner@example.test',
      email_confirmed_at: '2026-01-01T00:00:00Z',
      app_metadata: { provider: 'email', providers: ['email'] },
      user_metadata: {},
      created_at: '2026-01-01T00:00:00Z',
    },
  }
  await page.addInitScript((value) => {
    window.localStorage.setItem('sb-e2e-auth-token', value)
  }, JSON.stringify(session))
}

export interface ApiState {
  workspaces: WorkspaceRecord[]
  members: Array<{ id: string; user_id: string; role: Role; created_at: string }>
  memberListRequests: number
}

export async function installApi(
  page: Page,
  options: {
    role?: Role
    workspaces?: WorkspaceRecord[]
    members?: ApiState['members']
  } = {},
): Promise<ApiState> {
  const state: ApiState = {
    workspaces: options.workspaces ?? [
      {
        id: WORKSPACE_ID,
        name: 'Demo Tutoring Workspace',
        role: options.role ?? 'owner',
        timezone: 'Asia/Kolkata',
        currency: 'INR',
        is_demo: false,
        created_at: '2026-01-01T00:00:00+00:00',
      },
    ],
    members: options.members ?? [
      {
        id: MEMBER_ID,
        user_id: USER_ID,
        role: options.role ?? 'owner',
        created_at: '2026-01-01T00:00:00+00:00',
      },
    ],
    memberListRequests: 0,
  }

  await page.route('**/api/v1/**', async (route) => {
    const request = route.request()
    const url = new URL(request.url())
    const path = url.pathname
    const json = (data: unknown, status = 200) =>
      route.fulfill({
        status,
        contentType: 'application/json',
        body: JSON.stringify(data),
      })

    if (request.method() === 'GET' && path === '/api/v1/me') {
      return json({ user_id: USER_ID })
    }
    if (request.method() === 'GET' && path === '/api/v1/me/workspaces') {
      return json({ workspaces: state.workspaces })
    }
    if (request.method() === 'POST' && path === '/api/v1/workspaces') {
      const body = request.postDataJSON() as { name: string; timezone?: string }
      const created: WorkspaceRecord = {
        id: '44444444-4444-4444-8444-444444444444',
        name: body.name,
        role: 'owner',
        timezone: body.timezone ?? 'Asia/Kolkata',
        currency: 'INR',
        is_demo: false,
        created_at: '2026-12-23T00:00:00+00:00',
      }
      state.workspaces = [created]
      state.members = [
        {
          id: '66666666-6666-4666-8666-666666666666',
          user_id: USER_ID,
          role: 'owner',
          created_at: '2026-12-23T00:00:00+00:00',
        },
      ]
      return json(created, 201)
    }

    const workspaceMatch = path.match(/^\/api\/v1\/workspaces\/([0-9a-f-]+)$/)
    if (request.method() === 'GET' && workspaceMatch) {
      const workspace = state.workspaces.find((item) => item.id === workspaceMatch[1])
      return workspace
        ? json(workspace)
        : json({ error: { code: 'not_found', message: 'Not found.' } }, 404)
    }

    const membersMatch = path.match(/^\/api\/v1\/workspaces\/([0-9a-f-]+)\/members$/)
    if (membersMatch && request.method() === 'GET') {
      state.memberListRequests += 1
      return json({ members: state.members })
    }
    if (membersMatch && request.method() === 'POST') {
      const body = request.postDataJSON() as { user_id: string; role: Role }
      const member = {
        id: '77777777-7777-4777-8777-777777777777',
        user_id: body.user_id,
        role: body.role,
        created_at: '2026-12-23T00:00:00+00:00',
      }
      state.members = [...state.members, member]
      return json(member, 201)
    }

    const memberMatch = path.match(/^\/api\/v1\/workspaces\/([0-9a-f-]+)\/members\/([0-9a-f-]+)$/)
    if (memberMatch && request.method() === 'PATCH') {
      const body = request.postDataJSON() as { role: Role }
      state.members = state.members.map((member) =>
        member.id === memberMatch[2] ? { ...member, role: body.role } : member,
      )
      const updated = state.members.find((member) => member.id === memberMatch[2])
      return updated
        ? json(updated)
        : json({ error: { code: 'not_found', message: 'Not found.' } }, 404)
    }
    if (memberMatch && request.method() === 'DELETE') {
      state.members = state.members.filter((member) => member.id !== memberMatch[2])
      return route.fulfill({ status: 204 })
    }

    return json({ error: { code: 'not_found', message: 'Not found.' } }, 404)
  })

  return state
}

export async function gotoAuthenticatedOverview(page: Page, role: Role = 'owner'): Promise<void> {
  await seedSession(page)
  await installApi(page, { role })
  await page.goto('/overview')
  await page.getByRole('heading', { name: 'Demo Tutoring Workspace' }).waitFor()
}
