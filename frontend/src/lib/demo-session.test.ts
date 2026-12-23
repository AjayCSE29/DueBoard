import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import {
  DEMO_TOKEN_STORAGE_KEY,
  DemoSessionService,
  DemoStorageUnavailableError,
  createDemoTokenStore,
} from './demo-session'

function jsonResponse(payload: unknown, status = 200): Response {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

const issued = {
  token: 'x'.repeat(64),
  token_type: 'demo',
  expires_at: '2030-01-01T00:00:00+00:00',
  seed_version: 'demo.v1',
  label: 'Synthetic demo — not real data',
}

const activeStatus = {
  expires_at: issued.expires_at,
  seed_version: issued.seed_version,
  label: issued.label,
  active: true,
}

function fakeStorage(overrides: Partial<Storage> = {}): Storage {
  const data = new Map<string, string>()
  const storage = {
    get length() {
      return data.size
    },
    clear: () => data.clear(),
    getItem: (key: string) => data.get(key) ?? null,
    key: (index: number) => [...data.keys()][index] ?? null,
    removeItem: (key: string) => {
      data.delete(key)
    },
    setItem: (key: string, value: string) => {
      data.set(key, value)
    },
  } as Storage
  return Object.assign(storage, overrides)
}

beforeEach(() => {
  window.sessionStorage.clear()
  window.localStorage.clear()
  vi.unstubAllGlobals()
})

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('demo token storage', () => {
  it('uses only the documented sessionStorage key', () => {
    const store = createDemoTokenStore()
    store.assertWritable(64)
    store.write('token-value')

    expect(window.sessionStorage.getItem(DEMO_TOKEN_STORAGE_KEY)).toBe('token-value')
    expect(window.localStorage.length).toBe(0)
    expect(store.read()).toBe('token-value')
    store.clear()
    expect(window.sessionStorage.getItem(DEMO_TOKEN_STORAGE_KEY)).toBeNull()
  })

  it('detects an inaccessible sessionStorage getter', () => {
    vi.spyOn(window, 'sessionStorage', 'get').mockImplementation(() => {
      throw new Error('blocked')
    })

    const store = createDemoTokenStore()

    expect(() => store.assertWritable(64)).toThrow(DemoStorageUnavailableError)
  })

  it('detects unavailable storage', () => {
    const store = createDemoTokenStore(null)
    expect(() => store.assertWritable(64)).toThrow(DemoStorageUnavailableError)
  })

  it('detects a write failure during the preflight probe', () => {
    const storage = fakeStorage({
      setItem: () => {
        throw new Error('write failed')
      },
    })
    const store = createDemoTokenStore(storage)
    expect(() => store.assertWritable(64)).toThrow(DemoStorageUnavailableError)
  })

  it('detects insufficient capacity for a 64-character token', () => {
    const storage = fakeStorage({
      setItem: () => {
        throw new DOMException('quota', 'QuotaExceededError')
      },
    })
    const store = createDemoTokenStore(storage)
    expect(() => store.assertWritable(64)).toThrow(DemoStorageUnavailableError)
  })
})

describe('DemoSessionService', () => {
  it('issues a token anonymously and stores only after the server response', async () => {
    const store = createDemoTokenStore()
    const service = new DemoSessionService('http://api.test', store)
    let resolveFetch: ((response: Response) => void) | undefined
    let notifyFetchStarted: (() => void) | undefined
    const fetchStarted = new Promise<void>((resolve) => {
      notifyFetchStarted = resolve
    })
    vi.stubGlobal(
      'fetch',
      vi.fn((_input: RequestInfo | URL, init?: RequestInit) => {
        const headers = new Headers(init?.headers)
        expect(init?.method).toBe('POST')
        expect(headers.get('Authorization')).toBeNull()
        expect(headers.get('X-Demo-Token')).toBeNull()
        notifyFetchStarted?.()
        return new Promise<Response>((resolve) => {
          resolveFetch = resolve
        })
      }),
    )

    const pending = service.issue()
    await fetchStarted
    expect(store.hasToken()).toBe(false)
    resolveFetch?.(jsonResponse(issued, 201))
    const summary = await pending

    expect(summary).toEqual({
      expiresAt: issued.expires_at,
      seedVersion: issued.seed_version,
      label: issued.label,
    })
    expect(summary).not.toHaveProperty('token')
    expect(store.read()).toBe(issued.token)
    expect(window.localStorage.length).toBe(0)
  })

  it('prevents issuance when storage is unavailable', async () => {
    const service = new DemoSessionService('http://api.test', createDemoTokenStore(null))
    const fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)

    await expect(service.issue()).rejects.toBeInstanceOf(DemoStorageUnavailableError)
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('revokes a newly issued token when post-issuance storage fails', async () => {
    let actualWriteAttempted = false
    const storage = fakeStorage()
    const baseSetItem = storage.setItem.bind(storage)
    storage.setItem = (key: string, value: string) => {
      if (key === DEMO_TOKEN_STORAGE_KEY) {
        actualWriteAttempted = true
        throw new DOMException('quota', 'QuotaExceededError')
      }
      baseSetItem(key, value)
    }
    const store = createDemoTokenStore(storage)
    const service = new DemoSessionService('http://api.test', store)
    const fetchMock = vi.fn((_input: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === 'POST') return Promise.resolve(jsonResponse(issued, 201))
      if (init?.method === 'DELETE') {
        expect(new Headers(init.headers).get('X-Demo-Token')).toBe(issued.token)
        return Promise.resolve(new Response(null, { status: 204 }))
      }
      return Promise.reject(new Error('Unexpected request'))
    })
    vi.stubGlobal('fetch', fetchMock)

    await expect(service.issue()).rejects.toBeInstanceOf(DemoStorageUnavailableError)

    expect(actualWriteAttempted).toBe(true)
    expect(fetchMock).toHaveBeenCalledTimes(2)
    expect(store.hasToken()).toBe(false)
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
        return Promise.resolve(jsonResponse(activeStatus))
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

  it('clears a stored token only for HTTP 401', async () => {
    const store = createDemoTokenStore()
    store.write('stale-token')
    const service = new DemoSessionService('http://api.test', store)
    vi.stubGlobal(
      'fetch',
      vi.fn(() =>
        Promise.resolve(
          jsonResponse({ error: { code: 'demo_unauthorized', message: 'No.' } }, 401),
        ),
      ),
    )

    await expect(service.restore()).resolves.toMatchObject({ status: 'invalid' })
    expect(store.hasToken()).toBe(false)
  })

  it.each([429, 500, 503] as const)(
    'retains a stored token after HTTP %i during restore',
    async (status) => {
      const store = createDemoTokenStore()
      store.write('recoverable-token')
      const service = new DemoSessionService('http://api.test', store)
      vi.stubGlobal(
        'fetch',
        vi.fn(() =>
          Promise.resolve(
            jsonResponse({ error: { code: 'temporarily_unavailable', message: 'No.' } }, status),
          ),
        ),
      )

      await expect(service.restore()).resolves.toMatchObject({ status: 'unavailable' })
      expect(store.read()).toBe('recoverable-token')
    },
  )

  it('retains a stored token after a network failure', async () => {
    const store = createDemoTokenStore()
    store.write('recoverable-token')
    const service = new DemoSessionService('http://api.test', store)
    vi.stubGlobal(
      'fetch',
      vi.fn(() => Promise.reject(new Error('offline'))),
    )

    await expect(service.restore()).resolves.toMatchObject({ status: 'unavailable' })
    expect(store.read()).toBe('recoverable-token')
  })

  it('retains a stored token after an invalid server response', async () => {
    const store = createDemoTokenStore()
    store.write('recoverable-token')
    const service = new DemoSessionService('http://api.test', store)
    vi.stubGlobal(
      'fetch',
      vi.fn(() => Promise.resolve(jsonResponse({ unexpected: true }))),
    )

    await expect(service.restore()).resolves.toMatchObject({ status: 'unavailable' })
    expect(store.read()).toBe('recoverable-token')
  })

  it('restores the original session when a retry succeeds after an outage', async () => {
    const store = createDemoTokenStore()
    store.write('recoverable-token')
    const service = new DemoSessionService('http://api.test', store)
    const fetchMock = vi
      .fn<(input: RequestInfo | URL, init?: RequestInit) => Promise<Response>>()
      .mockResolvedValueOnce(
        jsonResponse({ error: { code: 'demo_unavailable', message: 'No.' } }, 503),
      )
      .mockResolvedValueOnce(jsonResponse(activeStatus))
    vi.stubGlobal('fetch', fetchMock)

    await expect(service.restore()).resolves.toMatchObject({ status: 'unavailable' })
    expect(store.read()).toBe('recoverable-token')

    await expect(service.restore()).resolves.toMatchObject({ status: 'active' })
    expect(store.read()).toBe('recoverable-token')
    for (const [, init] of fetchMock.mock.calls) {
      expect(init?.method ?? 'GET').toBe('GET')
    }
  })

  it('repeated failed retries do not issue new sessions', async () => {
    const store = createDemoTokenStore()
    store.write('recoverable-token')
    const service = new DemoSessionService('http://api.test', store)
    const fetchMock = vi.fn<(input: RequestInfo | URL, init?: RequestInit) => Promise<Response>>(
      () =>
        Promise.resolve(jsonResponse({ error: { code: 'demo_unavailable', message: 'No.' } }, 503)),
    )
    vi.stubGlobal('fetch', fetchMock)

    for (let attempt = 0; attempt < 3; attempt += 1) {
      await expect(service.restore()).resolves.toMatchObject({ status: 'unavailable' })
      expect(store.read()).toBe('recoverable-token')
    }
    expect(fetchMock).toHaveBeenCalledTimes(3)
    for (const [, init] of fetchMock.mock.calls) {
      expect(init?.method ?? 'GET').toBe('GET')
    }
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
        return Promise.resolve(jsonResponse({ ...issued, token: 'n'.repeat(64) }, 201))
      }),
    )

    await service.reset()

    expect(store.read()).toBe('n'.repeat(64))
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
