import { afterEach, describe, expect, it, vi } from 'vitest'
import { z } from 'zod'

import { ApiClient, ApiError, userFacingError, type ApiCredential } from './api-client'

const schema = z.object({ value: z.string() })

function client(overrides?: {
  credential?: ApiCredential | null
  onUnauthorized?: () => void
}): ApiClient {
  return new ApiClient({
    baseUrl: 'http://api.test',
    getCredential: () =>
      Promise.resolve(
        overrides?.credential === undefined
          ? { type: 'bearer', token: 'token' }
          : overrides.credential,
      ),
    onUnauthorized: overrides?.onUnauthorized,
  })
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('ApiClient', () => {
  it('attaches only the bearer credential and parses typed responses', async () => {
    const fetchMock = vi.fn((_input: RequestInfo | URL, init?: RequestInit) => {
      const headers = new Headers(init?.headers)
      expect(headers.get('Authorization')).toBe('Bearer token')
      expect(headers.get('X-Demo-Token')).toBeNull()
      return Promise.resolve(new Response(JSON.stringify({ value: 'ok' }), { status: 200 }))
    })
    vi.stubGlobal('fetch', fetchMock)

    await expect(client().request('/test', schema)).resolves.toEqual({ value: 'ok' })
  })

  it('attaches only the demo credential', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn((_input: RequestInfo | URL, init?: RequestInit) => {
        const headers = new Headers(init?.headers)
        expect(headers.get('X-Demo-Token')).toBe('demo-token')
        expect(headers.get('Authorization')).toBeNull()
        return Promise.resolve(new Response(JSON.stringify({ value: 'ok' }), { status: 200 }))
      }),
    )

    await expect(
      client({ credential: { type: 'demo', token: 'demo-token' } }).request('/test', schema),
    ).resolves.toEqual({ value: 'ok' })
  })

  it('sends no credential for an explicit anonymous request', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn((_input: RequestInfo | URL, init?: RequestInit) => {
        const headers = new Headers(init?.headers)
        expect(headers.get('Authorization')).toBeNull()
        expect(headers.get('X-Demo-Token')).toBeNull()
        return Promise.resolve(new Response(JSON.stringify({ value: 'ok' }), { status: 200 }))
      }),
    )

    await expect(
      client().request('/test', schema, { method: 'POST', auth: 'none' }),
    ).resolves.toEqual({ value: 'ok' })
  })

  it('never sends both credentials even if a caller supplies a conflicting header', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn((_input: RequestInfo | URL, init?: RequestInit) => {
        const headers = new Headers(init?.headers)
        expect(headers.get('Authorization')).toBe('Bearer token')
        expect(headers.get('X-Demo-Token')).toBeNull()
        return Promise.resolve(new Response(JSON.stringify({ value: 'ok' }), { status: 200 }))
      }),
    )

    await expect(
      client().request('/test', schema, {
        headers: { Authorization: 'Bearer wrong', 'X-Demo-Token': 'wrong' },
      }),
    ).resolves.toEqual({ value: 'ok' })
  })

  it('normalizes a 401 error and invokes unauthorized handling', async () => {
    const onUnauthorized = vi.fn()
    vi.stubGlobal(
      'fetch',
      vi.fn(() =>
        Promise.resolve(
          new Response(
            JSON.stringify({
              error: { code: 'unauthorized', message: 'Authentication failed.', request_id: 'r1' },
            }),
            { status: 401 },
          ),
        ),
      ),
    )

    await expect(client({ onUnauthorized }).request('/test', schema)).rejects.toMatchObject({
      status: 401,
      code: 'unauthorized',
      requestId: 'r1',
    })
    expect(onUnauthorized).toHaveBeenCalledOnce()
  })

  it.each([
    [403, 'forbidden', 'You do not have permission.'],
    [404, 'not_found', 'Not found.'],
    [422, 'validation_error', 'Invalid data.'],
    [429, 'demo_rate_limited', 'Too many.'],
    [503, 'database_unavailable', 'Unavailable.'],
  ])('normalizes HTTP %i errors', async (status, code, message) => {
    vi.stubGlobal(
      'fetch',
      vi.fn(() =>
        Promise.resolve(new Response(JSON.stringify({ error: { code, message } }), { status })),
      ),
    )
    await expect(client().request('/test', schema)).rejects.toMatchObject({ status, code, message })
  })

  it('rejects when no credential is available', async () => {
    await expect(client({ credential: null }).request('/test', schema)).rejects.toBeInstanceOf(
      ApiError,
    )
  })

  it('normalizes network failures', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(() => Promise.reject(new Error('offline'))),
    )
    await expect(client().request('/test', schema)).rejects.toMatchObject({
      status: 0,
      code: 'network_error',
    })
  })

  it('rejects malformed success payloads safely', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(() => Promise.resolve(new Response(JSON.stringify({ nope: true }), { status: 200 }))),
    )
    await expect(client().request('/test', schema)).rejects.toMatchObject({
      code: 'invalid_response',
    })
  })

  it('supports empty 204 void responses', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(() => Promise.resolve(new Response(null, { status: 204 }))),
    )
    await expect(client().requestVoid('/test', { method: 'DELETE' })).resolves.toBeUndefined()
  })

  it('provides safe user-facing messages', () => {
    expect(userFacingError(new ApiError(403, 'forbidden', 'No access.'))).toBe('No access.')
    expect(userFacingError(new Error('Known failure'))).toBe('Known failure')
    expect(userFacingError('unknown')).toBe('Something went wrong. Please try again.')
  })
})
