import { z } from 'zod'

const errorEnvelopeSchema = z.object({
  error: z.object({
    code: z.string(),
    message: z.string(),
    request_id: z.string().optional(),
    details: z.unknown().optional(),
  }),
})

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly requestId: string | undefined
  readonly details: unknown

  constructor(
    status: number,
    code: string,
    message: string,
    options: { requestId?: string | undefined; details?: unknown } = {},
  ) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.requestId = options.requestId
    this.details = options.details
  }
}

export type ApiCredential = { type: 'bearer'; token: string } | { type: 'demo'; token: string }

export type CredentialProvider = () => Promise<ApiCredential | null>

export interface ApiRequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'DELETE'
  body?: unknown
  signal?: AbortSignal
  headers?: Record<string, string>
  auth?: 'required' | 'none'
}

export class ApiClient {
  private readonly baseUrl: string
  private readonly getCredential: CredentialProvider | undefined
  private readonly onUnauthorized: (() => void) | undefined

  constructor(options: {
    baseUrl: string
    getCredential?: CredentialProvider | undefined
    onUnauthorized?: (() => void) | undefined
  }) {
    this.baseUrl = options.baseUrl.replace(/\/+$/, '')
    this.getCredential = options.getCredential
    this.onUnauthorized = options.onUnauthorized
  }

  async request<T>(
    path: string,
    schema: z.ZodType<T>,
    options: ApiRequestOptions = {},
  ): Promise<T> {
    const response = await this.fetch(path, options)
    if (response.status === 204) {
      throw new ApiError(502, 'invalid_response', 'The server returned no response body.')
    }
    const payload = await this.readJson(response)
    const parsed = schema.safeParse(payload)
    if (!parsed.success) {
      throw new ApiError(502, 'invalid_response', 'The server returned an unexpected response.')
    }
    return parsed.data
  }

  async requestVoid(path: string, options: ApiRequestOptions = {}): Promise<void> {
    const response = await this.fetch(path, options)
    if (response.status === 204) return
    await this.readJson(response)
  }

  private async credential(options: ApiRequestOptions): Promise<ApiCredential | null> {
    if (options.auth === 'none') return null
    const credential = this.getCredential ? await this.getCredential() : null
    if (!credential?.token) {
      throw new ApiError(401, 'unauthorized', 'Your session has expired. Please sign in again.')
    }
    return credential
  }

  private headersWithCredential(
    options: ApiRequestOptions,
    credential: ApiCredential | null,
  ): Record<string, string> {
    const headers: Record<string, string> = {
      Accept: 'application/json',
      ...options.headers,
    }
    for (const key of Object.keys(headers)) {
      const normalized = key.toLowerCase()
      if (normalized === 'authorization' || normalized === 'x-demo-token') {
        delete headers[key]
      }
    }
    if (credential?.type === 'bearer') {
      headers.Authorization = `Bearer ${credential.token}`
    } else if (credential?.type === 'demo') {
      headers['X-Demo-Token'] = credential.token
    }
    return headers
  }

  private async fetch(path: string, options: ApiRequestOptions): Promise<Response> {
    const credential = await this.credential(options)

    const controller = new AbortController()
    const timeout = window.setTimeout(() => controller.abort(), 20_000)
    options.signal?.addEventListener('abort', () => controller.abort(), { once: true })

    const headers = this.headersWithCredential(options, credential)
    if (options.body !== undefined) headers['Content-Type'] = 'application/json'

    const requestInit: RequestInit = {
      method: options.method ?? 'GET',
      headers,
      signal: controller.signal,
    }
    if (options.body !== undefined) requestInit.body = JSON.stringify(options.body)

    let response: Response
    try {
      response = await fetch(`${this.baseUrl}${path}`, requestInit)
    } catch (error) {
      const message =
        error instanceof DOMException && error.name === 'AbortError'
          ? 'The request timed out. Please try again.'
          : 'Unable to reach DueBoard. Check your connection and try again.'
      throw new ApiError(0, 'network_error', message)
    } finally {
      window.clearTimeout(timeout)
    }

    if (!response.ok) {
      const payload = await this.readJson(response).catch(() => undefined)
      const parsed = errorEnvelopeSchema.safeParse(payload)
      const code = parsed.success ? parsed.data.error.code : 'request_failed'
      const message = parsed.success
        ? parsed.data.error.message
        : this.fallbackMessage(response.status)
      if (response.status === 401) this.onUnauthorized?.()
      throw new ApiError(response.status, code, message, {
        requestId: parsed.success ? parsed.data.error.request_id : undefined,
        details: parsed.success ? parsed.data.error.details : undefined,
      })
    }

    return response
  }

  private async readJson(response: Response): Promise<unknown> {
    const text = await response.text()
    if (!text) return undefined
    try {
      return JSON.parse(text) as unknown
    } catch {
      throw new ApiError(502, 'invalid_response', 'The server returned an unexpected response.')
    }
  }

  private fallbackMessage(status: number): string {
    switch (status) {
      case 401:
        return 'Your session has expired. Please sign in again.'
      case 403:
        return 'You do not have permission to perform this action.'
      case 404:
        return 'The requested item was not found.'
      case 422:
        return 'Please check the submitted information and try again.'
      case 429:
        return 'Too many requests. Please try again shortly.'
      case 503:
        return 'DueBoard is temporarily unavailable. Please try again shortly.'
      default:
        return 'The request could not be completed.'
    }
  }
}

export function userFacingError(error: unknown): string {
  if (error instanceof ApiError) return error.message
  if (error instanceof Error) return error.message
  return 'Something went wrong. Please try again.'
}
