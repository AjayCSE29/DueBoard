import { AlertTriangle } from 'lucide-react'

import { BrandMark } from '../components/brand-mark'

export function ConfigScreen({ issues }: { issues: string[] }) {
  return (
    <main className="flex min-h-screen items-center justify-center bg-[#FAFAF5] px-4 py-12">
      <section className="w-full max-w-xl border border-neutral-200 bg-white p-6 shadow-sm sm:p-8">
        <BrandMark />
        <div className="mt-6 flex items-start gap-3">
          <AlertTriangle aria-hidden="true" className="mt-0.5 size-5 shrink-0 text-amber-700" />
          <div className="space-y-2">
            <h1 className="text-xl font-semibold text-[#333333]">Configuration required</h1>
            <p className="text-sm leading-6 text-neutral-600">
              DueBoard cannot start because its public frontend configuration is incomplete or
              invalid. Add the Vite environment variables below and restart the development server.
            </p>
          </div>
        </div>
        <ul className="mt-5 space-y-2 border border-neutral-200 bg-neutral-50 p-3 text-sm text-neutral-700">
          {issues.map((issue) => (
            <li key={issue}>{issue}</li>
          ))}
        </ul>
        <div className="mt-5 space-y-2 text-sm leading-6 text-neutral-600">
          <p>Required public variables:</p>
          <ul className="list-inside list-disc font-mono text-xs">
            <li>VITE_API_BASE_URL (both modes)</li>
            <li>VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY (normal sign-in)</li>
            <li>VITE_DEMO_ENTRY_ENABLED=true to allow demo entry without Supabase config</li>
          </ul>
          <p>
            Only public Supabase anon credentials belong in the frontend. Never add a service-role,
            database, or AI provider key. The synthetic demo uses no Supabase client.
          </p>
        </div>
      </section>
    </main>
  )
}
