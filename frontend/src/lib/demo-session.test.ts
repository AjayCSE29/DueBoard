import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { DEMO_TOKEN_STORAGE_KEY, DemoSessionService, createDemoTokenStore } from './demo-session'

function jsonResponse(payload: unknown, status = 200): Response {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

const issued = {
  token: 'raw-demo-token',
  token_type: 'demo',
  expires_at: '2030-01-01T00:00:00+00:00',
  seed_version: 'demo.v1',
  label: 'Synthetic demo — not real data',
}

beforeEach(() => {
  window.sessionStorage.clear()
  window.localStorage.clear()
  vi.unstubAllGlobals()
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('demo token storage', () => {
  it('uses only the documented sessionStorage key', () => {
    const store = createDemoTokenStore()
    store.write('token-value')

    expect(window.sessionStorage.getItem(DEMO_TOKEN_STORAGE_KEY)).toBe('token-value')
    expect(window.localStorage.length).toBe(0)
    expect(store.read()).toBe('token-value')
    store.clear()
    expect(window.sessionStorage.getItem(DEMO_TOKEN_STORAGE_KEY)).toBeNull()
  })
})

describe('DemoSessionService', () => {
  it('issues a token anonymously and stores only after success', async () => {
    const store = createDemoTokenStore()
    const service = new DemoSessionService('http://api.test', store)
    vi.stubGlobal(
      'fetch',
      vi.fn((_input: RequestInfo | URL, init?: RequestInit) => {
        const headers = new Headers(init?.headers)
        expect(init?.method).toBe('POST')
        expect(headers.get('Authorization')).toBeNull()
        expect(headers.get('X-Demo-Token')).toBeNull()
        return Promise.resolve(jsonResponse(issued, 201))
      }),
    )

    const summary = await service.issue()

    expect(summary).toEqual({
      expiresAt: issued.expires_at,
      seedVersion: issued.seed_version,
      label: issued.label,
    })
    expect(summary).not.toHaveProperty('token')
    expect(store.read()).toBe(issued.token)
    expect(window.localStorage.length).toBe(0)
  })

  it('does not store a token when issuance fails', async () => {
    const store = createDemoTokenStore()
    const service = new DemoSessionService('http://api.test', store)
    vi.stubGlobal(
      'fetch',
      vi.fn(() =>
        Promise.resolve(
          jsonResponse({ error: { code: 'demo_unavailable', message: 'Unavailable.' } }, 503),
        ),
      ),
    )

    await expect(service.issue()).rejects.toMatchObject({ status: 503 })
    expect(store.hasToken()).toBe(false)
  })

  it('restores an active session using the demo header only', async () => {
    const store = createDemoTokenStore()
    store.write('existing-token')
    const service = new DemoSessionService('http://api.test', store)
    vi.stubGlobal(
      'fetch',
      vi.fn((_input: RequestInfo | URL, init?: RequestInit) => {
        const headers = new Headers(init?.headers)
        expect(headers.get('X-Demo-Token')).toBe('existing-token')
        expect(headers.get('Authorization')).toBeNull()
        return Promise.resolve(
          jsonResponse({
            expires_at: issued.expires_at,
            seed_version: issued.seed_version,
            label: issued.label,
            active: true,
          }),
        )
      }),
    )

    await expect(service.restore()).resolves.toEqual({
      status: 'active',
      session: {
        expiresAt: issued.expires_at,
        seedVersion: issued.seed_version,
        label: issued.label,
      },
    })
    expect(store.read()).toBe('existing-token')
  })

  it.each([
    [401, 'invalid'],
    [503, 'unavailable'],
  ] as const)('clears a stored token after a %i restore failure', async (status, result) => {
    const store = createDemoTokenStore()
    store.write('stale-token')
    const service = new DemoSessionService('http://api.test', store)
    vi.stubGlobal(
      'fetch',
      vi.fn(() =>
        Promise.resolve(
          jsonResponse({ error: { code: 'demo_unauthorized', message: 'No.' } }, status),
        ),
      ),
    )

    const restored = await service.restore()

    expect(restored.status).toBe(result)
    expect(store.hasToken()).toBe(false)
  })

  it('replaces the old token on reset and never keeps both', async () => {
    const store = createDemoTokenStore()
    store.write('old-token')
    const service = new DemoSessionService('http://api.test', store)
    vi.stubGlobal(
      'fetch',
      vi.fn((_input: RequestInfo | URL, init?: RequestInit) => {
        const headers = new Headers(init?.headers)
        expect(headers.get('X-Demo-Token')).toBe('old-token')
        expect(headers.get('Authorization')).toBeNull()
        return Promise.resolve(jsonResponse({ ...issued, token: 'new-token' }, 201))
      }),
    )

    await service.reset()

    expect(store.read()).toBe('new-token')
    expect(window.sessionStorage.length).toBe(1)
    expect(window.localStorage.length).toBe(0)
  })

  it('clears the token even when server-side revocation cannot be confirmed', async () => {
    const store = createDemoTokenStore()
    store.write('token-to-revoke')
    const service = new DemoSessionService('http://api.test', store)
    vi.stubGlobal(
      'fetch',
      vi.fn(() =>
        Promise.resolve(jsonResponse({ error: { code: 'demo_unavailable', message: 'No.' } }, 503)),
      ),
    )

    await expect(service.revokeCurrent()).resolves.toEqual({ confirmed: false })
    expect(store.hasToken()).toBe(false)
  })

  it('reports confirmed revocation on a successful delete', async () => {
    const store = createDemoTokenStore()
    store.write('token-to-revoke')
    const service = new DemoSessionService('http://api.test', store)
    vi.stubGlobal(
      'fetch',
      vi.fn((_input: RequestInfo | URL, init?: RequestInit) => {
        expect(init?.method).toBe('DELETE')
        return Promise.resolve(new Response(null, { status: 204 }))
      }),
    )

    await expect(service.revokeCurrent()).resolves.toEqual({ confirmed: true })
    expect(store.hasToken()).toBe(false)
  })
})
