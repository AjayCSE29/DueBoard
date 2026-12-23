import { describe, expect, it } from 'vitest'

import { parseEnvironment } from './env'

const normal = {
  VITE_API_BASE_URL: 'http://localhost:8000',
  VITE_SUPABASE_URL: 'https://project.supabase.co',
  VITE_SUPABASE_ANON_KEY: 'public-anon-key-value',
}

describe('parseEnvironment', () => {
  it('accepts and normalizes normal-mode configuration', () => {
    const result = parseEnvironment({
      ...normal,
      VITE_API_BASE_URL: 'http://localhost:8000/',
    })
    expect(result.ok).toBe(true)
    if (result.ok) {
      expect(result.env.VITE_API_BASE_URL).toBe('http://localhost:8000')
      expect(result.env.VITE_SUPABASE_URL).toBe('https://project.supabase.co')
      expect(result.env.VITE_SUPABASE_ANON_KEY).toBe('public-anon-key-value')
      expect(result.env.VITE_DEMO_ENTRY_ENABLED).toBe(false)
    }
  })

  it('allows demo-only configuration without Supabase settings', () => {
    const result = parseEnvironment({
      VITE_API_BASE_URL: 'http://localhost:8000',
      VITE_DEMO_ENTRY_ENABLED: 'true',
    })
    expect(result.ok).toBe(true)
    if (result.ok) {
      expect(result.env.VITE_SUPABASE_URL).toBeNull()
      expect(result.env.VITE_SUPABASE_ANON_KEY).toBeNull()
      expect(result.env.VITE_DEMO_ENTRY_ENABLED).toBe(true)
    }
  })

  it('requires the API URL in both modes', () => {
    const result = parseEnvironment({ VITE_DEMO_ENTRY_ENABLED: 'true' })
    expect(result.ok).toBe(false)
    if (!result.ok) {
      expect(result.issues.join(' ')).toContain('VITE_API_BASE_URL')
    }
  })

  it('requires Supabase configuration when demo entry is disabled', () => {
    const result = parseEnvironment({ VITE_API_BASE_URL: 'http://localhost:8000' })
    expect(result.ok).toBe(false)
    if (!result.ok) {
      expect(result.issues.join(' ')).toContain('VITE_SUPABASE_URL')
    }
  })

  it('requires Supabase URL and anon key to be provided together', () => {
    const result = parseEnvironment({
      VITE_API_BASE_URL: 'http://localhost:8000',
      VITE_SUPABASE_URL: 'https://project.supabase.co',
      VITE_DEMO_ENTRY_ENABLED: 'true',
    })
    expect(result.ok).toBe(false)
    if (!result.ok) {
      expect(result.issues.join(' ')).toContain('provided together')
    }
  })

  it('requires HTTPS for a non-local Supabase URL', () => {
    const result = parseEnvironment({
      ...normal,
      VITE_SUPABASE_URL: 'http://project.supabase.co',
    })
    expect(result.ok).toBe(false)
  })

  it('allows localhost HTTP for local Supabase development', () => {
    const result = parseEnvironment({
      ...normal,
      VITE_SUPABASE_URL: 'http://127.0.0.1:54321',
    })
    expect(result.ok).toBe(true)
  })

  it('rejects untouched template placeholders', () => {
    const result = parseEnvironment({
      ...normal,
      VITE_SUPABASE_URL: 'https://your-project-ref.supabase.co',
      VITE_SUPABASE_ANON_KEY: 'replace-with-anon-key',
    })
    expect(result.ok).toBe(false)
  })

  it('rejects invalid API URLs', () => {
    const result = parseEnvironment({ ...normal, VITE_API_BASE_URL: 'not-a-url' })
    expect(result.ok).toBe(false)
  })

  it('rejects an invalid demo entry flag', () => {
    const result = parseEnvironment({ ...normal, VITE_DEMO_ENTRY_ENABLED: 'yes' })
    expect(result.ok).toBe(false)
    if (!result.ok) {
      expect(result.issues.join(' ')).toContain('VITE_DEMO_ENTRY_ENABLED')
    }
  })
})
