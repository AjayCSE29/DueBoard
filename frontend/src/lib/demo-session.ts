import { z } from 'zod'

import { ApiClient, ApiError, type ApiCredential } from './api-client'

export const DEMO_TOKEN_STORAGE_KEY = 'dueboard.demoToken'
export const DEMO_TOKEN_LENGTH = 64
const DEMO_TOKEN_PROBE_KEY = `${DEMO_TOKEN_STORAGE_KEY}.probe`

export class DemoStorageUnavailableError extends Error {
  constructor() {
    super(
      'Browser session storage is unavailable, so the demo session cannot be stored safely. Enable session storage for this site and try again.',
    )
    this.name = 'DemoStorageUnavailableError'
  }
}

const demoSessionResponseSchema = z.object({
  token: z.string().min(1),
  token_type: z.literal('demo'),
  expires_at: z.string().min(1),
  seed_version: z.string().min(1),
  label: z.string().min(1),
})

const demoSessionStatusSchema = z.object({
  expires_at: z.string().min(1),
  seed_version: z.string().min(1),
  label: z.string().min(1),
  active: z.literal(true),
})

export interface DemoSessionSummary {
  expiresAt: string
  seedVersion: string
  label: string
}

export interface DemoTokenStore {
  hasToken: () => boolean
  read: () => string | null
  assertWritable: (expectedLength: number) => void
  write: (token: string) => void
  clear: () => void
}

export type DemoRestoreResult =
  | { status: 'active'; session: DemoSessionSummary }
  | { status: 'missing' }
  | { status: 'invalid'; message: string }
  | { status: 'unavailable'; message: string }

export interface DemoRevokeResult {
  confirmed: boolean
}

function defaultSessionStorage(): Storage | null {
  try {
    return typeof window === 'undefined' ? null : window.sessionStorage
  } catch {
    return null
  }
}

export function createDemoTokenStore(
  storage: Storage | null = defaultSessionStorage(),
): DemoTokenStore {
  return {
    hasToken: () => {
      try {
        return Boolean(storage?.getItem(DEMO_TOKEN_STORAGE_KEY))
      } catch {
        return false
      }
    },
    read: () => {
      try {
        return storage?.getItem(DEMO_TOKEN_STORAGE_KEY) ?? null
      } catch {
        return null
      }
    },
    assertWritable: (expectedLength) => {
      if (!storage) throw new DemoStorageUnavailableError()
      const probe = 'x'.repeat(Math.max(1, expectedLength))
      try {
        storage.setItem(DEMO_TOKEN_PROBE_KEY, probe)
        if (storage.getItem(DEMO_TOKEN_PROBE_KEY) !== probe) {
          throw new Error('Storage probe read failed.')
        }
        storage.removeItem(DEMO_TOKEN_PROBE_KEY)
      } catch {
        try {
          storage.removeItem(DEMO_TOKEN_PROBE_KEY)
        } catch {
          // The storage is already unusable; there is nothing else to clean up.
        }
        throw new DemoStorageUnavailableError()
      }
    },
    write: (token) => {
      if (!storage) throw new DemoStorageUnavailableError()
      try {
        storage.setItem(DEMO_TOKEN_STORAGE_KEY, token)
      } catch {
        throw new DemoStorageUnavailableError()
      }
    },
    clear: () => {
      try {
        storage?.removeItem(DEMO_TOKEN_STORAGE_KEY)
      } catch {
        // The token is already unavailable; there is nothing else to clear.
      }
    },
  }
}

function summary(value: {
  expires_at: string
  seed_version: string
  label: string
}): DemoSessionSummary {
  return {
    expiresAt: value.expires_at,
    seedVersion: value.seed_version,
    label: value.label,
  }
}

export class DemoSessionService {
  private readonly baseUrl: string
  private readonly client: ApiClient
  private readonly store: DemoTokenStore

  constructor(baseUrl: string, store: DemoTokenStore = createDemoTokenStore()) {
    this.baseUrl = baseUrl
    this.store = store
    this.client = new ApiClient({
      baseUrl,
      getCredential: () => this.getCredential(),
    })
  }

  hasStoredToken(): boolean {
    return this.store.hasToken()
  }

  clearToken(): void {
    this.store.clear()
  }

  getCredential(): Promise<ApiCredential | null> {
    const token = this.store.read()
    return Promise.resolve(token ? { type: 'demo', token } : null)
  }

  async issue(): Promise<DemoSessionSummary> {
    this.store.assertWritable(DEMO_TOKEN_LENGTH)
    const response = await this.client.request('/api/v1/demo/sessions', demoSessionResponseSchema, {
      method: 'POST',
      auth: 'none',
    })
    try {
      this.store.write(response.token)
      if (this.store.read() !== response.token) {
        throw new DemoStorageUnavailableError()
      }
    } catch {
      await this.revokeIssuedToken(response.token)
      throw new DemoStorageUnavailableError()
    }
    return summary(response)
  }

  async restore(): Promise<DemoRestoreResult> {
    if (!this.store.hasToken()) return { status: 'missing' }
    try {
      const response = await this.client.request('/api/v1/demo/session', demoSessionStatusSchema)
      return { status: 'active', session: summary(response) }
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        this.store.clear()
        return {
          status: 'invalid',
          message: 'Your synthetic demo session expired or is no longer valid.',
        }
      }
      return {
        status: 'unavailable',
        message:
          'We could not verify your stored demo session. The session may still be valid; retry verification when the backend is available.',
      }
    }
  }

  private async revokeIssuedToken(token: string): Promise<void> {
    try {
      const client = new ApiClient({
        baseUrl: this.baseUrl,
        getCredential: () => Promise.resolve({ type: 'demo', token }),
      })
      await client.requestVoid('/api/v1/demo/session', { method: 'DELETE' })
    } catch {
      // Best effort: the token is never returned to the caller or logged.
    }
  }

  async reset(): Promise<DemoSessionSummary> {
    this.store.assertWritable(DEMO_TOKEN_LENGTH)
    try {
      const response = await this.client.request(
        '/api/v1/demo/session/reset',
        demoSessionResponseSchema,
        { method: 'POST' },
      )
      try {
        this.store.write(response.token)
        if (this.store.read() !== response.token) {
          throw new DemoStorageUnavailableError()
        }
      } catch {
        await this.revokeIssuedToken(response.token)
        throw new DemoStorageUnavailableError()
      }
      return summary(response)
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) this.store.clear()
      throw error
    }
  }

  async revokeCurrent(): Promise<DemoRevokeResult> {
    if (!this.store.hasToken()) {
      this.store.clear()
      return { confirmed: true }
    }
    try {
      await this.client.requestVoid('/api/v1/demo/session', { method: 'DELETE' })
      return { confirmed: true }
    } catch {
      return { confirmed: false }
    } finally {
      this.store.clear()
    }
  }
}
