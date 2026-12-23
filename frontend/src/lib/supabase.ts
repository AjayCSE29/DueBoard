import { createClient, type SupabaseClient } from '@supabase/supabase-js'

import type { AppEnv } from './env'

let cachedClient: SupabaseClient | null = null
let cachedKey = ''

export function createSupabaseClient(env: AppEnv): SupabaseClient {
  const key = `${env.VITE_SUPABASE_URL}\u0000${env.VITE_SUPABASE_ANON_KEY}`
  if (cachedClient && cachedKey === key) return cachedClient
  cachedClient = createClient(env.VITE_SUPABASE_URL, env.VITE_SUPABASE_ANON_KEY, {
    auth: {
      persistSession: true,
      autoRefreshToken: true,
      detectSessionInUrl: true,
    },
  })
  cachedKey = key
  return cachedClient
}
