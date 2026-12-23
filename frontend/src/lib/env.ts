import { z } from 'zod'

const envSchema = z.object({
  VITE_API_BASE_URL: z
    .string()
    .url('VITE_API_BASE_URL must be an absolute http(s) URL.')
    .refine((value) => /^https?:\/\//.test(value), 'VITE_API_BASE_URL must use http or https.'),
  VITE_SUPABASE_URL: z
    .string()
    .url('VITE_SUPABASE_URL must be an absolute URL.')
    .refine(
      (value) =>
        value.startsWith('https://') || /^http:\/\/(localhost|127\.0\.0\.1)(:|\/|$)/.test(value),
      'VITE_SUPABASE_URL must use HTTPS (HTTP is only allowed for localhost).',
    )
    .refine(
      (value) => !value.includes('your-project-ref'),
      'VITE_SUPABASE_URL still contains the template placeholder.',
    ),
  VITE_SUPABASE_ANON_KEY: z
    .string()
    .min(10, 'VITE_SUPABASE_ANON_KEY is required.')
    .refine(
      (value) => !value.includes('replace-with'),
      'VITE_SUPABASE_ANON_KEY still contains the template placeholder.',
    ),
})

export type AppEnv = z.infer<typeof envSchema>

export type EnvironmentResult = { ok: true; env: AppEnv } | { ok: false; issues: string[] }

export function parseEnvironment(source: Record<string, string | undefined>): EnvironmentResult {
  const parsed = envSchema.safeParse(source)
  if (!parsed.success) {
    return {
      ok: false,
      issues: parsed.error.issues.map((issue) => `${issue.path.join('.')}: ${issue.message}`),
    }
  }
  return {
    ok: true,
    env: {
      ...parsed.data,
      VITE_API_BASE_URL: parsed.data.VITE_API_BASE_URL.replace(/\/+$/, ''),
    },
  }
}

export function readEnvironment(): EnvironmentResult {
  return parseEnvironment(import.meta.env)
}
