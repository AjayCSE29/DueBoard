import { z } from 'zod'

import { ApiClient, ApiError, type ApiCredential } from './api-client'

export const DEMO_TOKEN_STORAGE_KEY = 'dueboard.demoToken'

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
    hasToken: () => Boolean(storage?.getItem(DEMO_TOKEN_STORAGE_KEY)),
    read: () => {
      try {
        return storage?.getItem(DEMO_TOKEN_STORAGE_KEY) ?? null
      } catch {
        return null
      }
    },
    write: (token) => {
      if (!storage) throw new Error('Browser session storage is unavailable.')
      storage.setItem(DEMO_TOKEN_STORAGE_KEY, token)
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
  private readonly client: ApiClient
  private readonly store: DemoTokenStore

  constructor(baseUrl: string, store: DemoTokenStore = createDemoTokenStore()) {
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
    const response = await this.client.request('/api/v1/demo/sessions', demoSessionResponseSchema, {
      method: 'POST',
      auth: 'none',
    })
    this.store.write(response.token)
    return summary(response)
  }

  async restore(): Promise<DemoRestoreResult> {
    if (!this.store.hasToken()) return { status: 'missing' }
    try {
      const response = await this.client.request('/api/v1/demo/session', demoSessionStatusSchema)
      return { status: 'active', session: summary(response) }
    } catch (error) {
      this.store.clear()
      if (error instanceof ApiError && error.status === 401) {
        return {
          status: 'invalid',
          message: 'Your synthetic demo session expired or is no longer valid.',
        }
      }
      return {
        status: 'unavailable',
        message: 'The synthetic demo session could not be verified. Please start a new demo.',
      }
    }
  }

  async reset(): Promise<DemoSessionSummary> {
    try {
      const response = await this.client.request(
        '/api/v1/demo/session/reset',
        demoSessionResponseSchema,
        { method: 'POST' },
      )
      this.store.write(response.token)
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
