import { FlaskConical, LogOut, UserRound } from 'lucide-react'
import { useNavigate } from 'react-router-dom'

import { useAuth } from './auth-context'

export function AccountMenu({ compact = false }: { compact?: boolean }) {
  const auth = useAuth()
  const navigate = useNavigate()

  if (auth.mode === 'demo') {
    return (
      <div className="rounded-md border border-amber-200 bg-amber-50 px-2.5 py-2">
        <div className="flex items-center gap-2">
          <FlaskConical aria-hidden="true" className="size-4 text-amber-800" />
          {compact ? null : (
            <span className="truncate text-xs font-medium text-amber-950">
              Synthetic demo session
            </span>
          )}
        </div>
        <button
          type="button"
          onClick={() => {
            void auth.exitDemo().finally(() => void navigate('/sign-in', { replace: true }))
          }}
          className="mt-2 flex w-full items-center gap-2 rounded px-1 py-1.5 text-left text-sm text-[#333333] hover:bg-amber-100 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#2E7D32]"
        >
          <LogOut aria-hidden="true" className="size-4" />
          Exit demo
        </button>
      </div>
    )
  }

  const email = auth.user?.email ?? 'Signed-in user'
  const id = auth.user?.id ?? ''

  return (
    <details className="group relative">
      <summary
        className="flex cursor-pointer list-none items-center justify-between gap-2 rounded-md border border-neutral-200 bg-white px-2.5 py-2 text-left text-sm hover:bg-neutral-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#2E7D32]"
        aria-label="Open account menu"
      >
        <span className="flex min-w-0 items-center gap-2">
          <span className="flex size-7 shrink-0 items-center justify-center rounded-full bg-neutral-100 text-neutral-600">
            <UserRound aria-hidden="true" className="size-4" />
          </span>
          {compact ? null : <span className="truncate text-xs text-neutral-600">{email}</span>}
        </span>
        <span aria-hidden="true" className="text-neutral-400">
          ▾
        </span>
      </summary>
      <div className="absolute right-0 bottom-full z-30 mb-2 w-64 rounded-md border border-neutral-200 bg-white p-2 shadow-lg lg:bottom-auto lg:top-full lg:mt-2">
        <div className="space-y-0.5 border-b border-neutral-100 px-2 py-2">
          <p className="truncate text-sm font-medium text-[#333333]">{email}</p>
          <p className="truncate text-xs text-neutral-500">{id ? `ID ${id.slice(0, 8)}` : ''}</p>
        </div>
        <button
          type="button"
          onClick={() => void auth.signOut()}
          className="mt-1 flex w-full items-center gap-2 rounded px-2 py-2 text-left text-sm text-[#333333] hover:bg-neutral-100 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#2E7D32]"
        >
          <LogOut aria-hidden="true" className="size-4" />
          Sign out
        </button>
      </div>
    </details>
  )
}
