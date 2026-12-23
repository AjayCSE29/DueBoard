import { describe, expect, it } from 'vitest'

import { parseEnvironment } from './env'

const valid = {
  VITE_API_BASE_URL: 'http://localhost:8000',
  VITE_SUPABASE_URL: 'https://project.supabase.co',
  VITE_SUPABASE_ANON_KEY: 'public-anon-key-value',
}

describe('parseEnvironment', () => {
  it('accepts and normalizes valid public configuration', () => {
    const result = parseEnvironment({ ...valid, VITE_API_BASE_URL: 'http://localhost:8000/' })
    expect(result.ok).toBe(true)
    if (result.ok) {
      expect(result.env.VITE_API_BASE_URL).toBe('http://localhost:8000')
      expect(result.env.VITE_SUPABASE_URL).toBe('https://project.supabase.co')
    }
  })

  it('reports missing values without exposing any secrets', () => {
    const result = parseEnvironment({})
    expect(result.ok).toBe(false)
    if (!result.ok) {
      expect(result.issues.join(' ')).toContain('VITE_API_BASE_URL')
      expect(result.issues.join(' ')).toContain('VITE_SUPABASE_ANON_KEY')
    }
  })

  it('requires HTTPS for a non-local Supabase URL', () => {
    const result = parseEnvironment({
      ...valid,
      VITE_SUPABASE_URL: 'http://project.supabase.co',
    })
    expect(result.ok).toBe(false)
  })

  it('allows localhost HTTP for local Supabase development', () => {
    const result = parseEnvironment({
      ...valid,
      VITE_SUPABASE_URL: 'http://127.0.0.1:54321',
    })
    expect(result.ok).toBe(true)
  })

  it('rejects untouched template placeholders', () => {
    const result = parseEnvironment({
      ...valid,
      VITE_SUPABASE_URL: 'https://your-project-ref.supabase.co',
      VITE_SUPABASE_ANON_KEY: 'replace-with-anon-key',
    })
    expect(result.ok).toBe(false)
  })

  it('rejects invalid API URLs', () => {
    const result = parseEnvironment({ ...valid, VITE_API_BASE_URL: 'not-a-url' })
    expect(result.ok).toBe(false)
  })
})
