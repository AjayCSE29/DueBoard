import { createClient, type SupabaseClient } from '@supabase/supabase-js'

let cachedClient: SupabaseClient | null = null
let cachedKey = ''

export function createSupabaseClient(url: string, anonKey: string): SupabaseClient {
  const key = `${url}\u0000${anonKey}`
  if (cachedClient && cachedKey === key) return cachedClient
  cachedClient = createClient(url, anonKey, {
    auth: {
      persistSession: true,
      autoRefreshToken: true,
      detectSessionInUrl: true,
    },
  })
  cachedKey = key
  return cachedClient
}
