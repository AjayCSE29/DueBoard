import { z } from 'zod'

const optionalString = z.preprocess(
  (value) => (typeof value === 'string' && value.trim() === '' ? undefined : value),
  z.string().optional(),
)

const demoEntryFlag = z
  .union([z.boolean(), z.enum(['true', 'false'])])
  .optional()
  .transform((value) => value === true || value === 'true')

const envSchema = z
  .object({
    VITE_API_BASE_URL: z
      .string()
      .url('VITE_API_BASE_URL must be an absolute http(s) URL.')
      .refine((value) => /^https?:\/\//.test(value), 'VITE_API_BASE_URL must use http or https.'),
    VITE_SUPABASE_URL: optionalString,
    VITE_SUPABASE_ANON_KEY: optionalString,
    VITE_DEMO_ENTRY_ENABLED: demoEntryFlag,
  })
  .superRefine((value, context) => {
    const hasUrl = Boolean(value.VITE_SUPABASE_URL)
    const hasKey = Boolean(value.VITE_SUPABASE_ANON_KEY)
    const demoEnabled = value.VITE_DEMO_ENTRY_ENABLED

    if (hasUrl !== hasKey) {
      context.addIssue({
        code: 'custom',
        path: ['VITE_SUPABASE_URL'],
        message: 'VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY must be provided together.',
      })
    }
    if (!hasUrl && !hasKey && !demoEnabled) {
      context.addIssue({
        code: 'custom',
        path: ['VITE_SUPABASE_URL'],
        message:
          'VITE_SUPABASE_URL is required for normal authentication unless VITE_DEMO_ENTRY_ENABLED=true.',
      })
    }
    if (!hasUrl || !hasKey) return

    const supabaseUrl = z
      .string()
      .url('VITE_SUPABASE_URL must be an absolute URL.')
      .refine(
        (url) =>
          url.startsWith('https://') || /^http:\/\/(localhost|127\.0\.0\.1)(:|\/|$)/.test(url),
        'VITE_SUPABASE_URL must use HTTPS (HTTP is only allowed for localhost).',
      )
      .refine(
        (url) => !url.includes('your-project-ref'),
        'VITE_SUPABASE_URL still contains the template placeholder.',
      )
      .safeParse(value.VITE_SUPABASE_URL)
    if (!supabaseUrl.success) {
      for (const issue of supabaseUrl.error.issues) {
        context.addIssue({ ...issue, path: ['VITE_SUPABASE_URL'] })
      }
    }

    const anonKey = z
      .string()
      .min(10, 'VITE_SUPABASE_ANON_KEY is required.')
      .refine(
        (key) => !key.includes('replace-with'),
        'VITE_SUPABASE_ANON_KEY still contains the template placeholder.',
      )
      .safeParse(value.VITE_SUPABASE_ANON_KEY)
    if (!anonKey.success) {
      for (const issue of anonKey.error.issues) {
        context.addIssue({ ...issue, path: ['VITE_SUPABASE_ANON_KEY'] })
      }
    }
  })

export interface AppEnv {
  VITE_API_BASE_URL: string
  VITE_DEMO_ENTRY_ENABLED: boolean
  VITE_SUPABASE_URL: string | null
  VITE_SUPABASE_ANON_KEY: string | null
}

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
      VITE_API_BASE_URL: parsed.data.VITE_API_BASE_URL.replace(/\/+$/, ''),
      VITE_DEMO_ENTRY_ENABLED: parsed.data.VITE_DEMO_ENTRY_ENABLED,
      VITE_SUPABASE_URL: parsed.data.VITE_SUPABASE_URL?.replace(/\/+$/, '') ?? null,
      VITE_SUPABASE_ANON_KEY: parsed.data.VITE_SUPABASE_ANON_KEY ?? null,
    },
  }
}

export function readEnvironment(): EnvironmentResult {
  return parseEnvironment(import.meta.env)
}

export function hasNormalAuthConfiguration(env: AppEnv): boolean {
  return Boolean(env.VITE_SUPABASE_URL && env.VITE_SUPABASE_ANON_KEY)
}
