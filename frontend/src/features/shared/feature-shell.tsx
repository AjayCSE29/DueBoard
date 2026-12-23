import type { ReactNode } from 'react'

import { PageHeader } from '../../components/page-header'
import { BackendPendingState } from '../../components/states'
import { Badge } from '../../components/ui/badge'
import { useWorkspace } from '../../app/workspace-context'
import { useAuth } from '../../features/auth/auth-context'
import { ROLE_LABELS } from '../../lib/permissions'

export function FeatureShell({
  eyebrow,
  title,
  description,
  backendDescription,
  planned,
  actions,
}: {
  eyebrow: string
  title: string
  description: string
  backendDescription: string
  planned: string[]
  actions?: ReactNode
}) {
  const { role } = useWorkspace()
  const auth = useAuth()
  const isDemo = auth.mode === 'demo'
  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow={eyebrow}
        title={title}
        description={description}
        actions={
          actions ??
          (isDemo ? (
            <Badge tone="warning">Synthetic demo</Badge>
          ) : role ? (
            <Badge tone={role === 'viewer' ? 'neutral' : 'info'}>
              {ROLE_LABELS[role]}
              {role === 'viewer' ? ' · read-only' : ''}
            </Badge>
          ) : null)
        }
      />
      <BackendPendingState area={title} description={backendDescription} />
      <section className="border border-neutral-200 bg-white p-5">
        <h2 className="text-sm font-semibold text-[#333333]">What this screen will show</h2>
        <ul className="mt-3 grid gap-2 text-sm leading-6 text-neutral-600 sm:grid-cols-2">
          {planned.map((item) => (
            <li key={item} className="flex gap-2">
              <span
                aria-hidden="true"
                className="mt-2 size-1.5 shrink-0 rounded-full bg-[#2E7D32]"
              />
              {item}
            </li>
          ))}
        </ul>
        <p className="mt-4 border-t border-neutral-100 pt-3 text-xs leading-5 text-neutral-500">
          {isDemo
            ? 'This is a synthetic demo route. Demo business-data APIs are not available in this phase, so no fictional records, totals or statuses are fabricated here.'
            : 'No filters, totals, statuses or actions are shown until the backend endpoint exists and returns workspace-scoped data.'}
        </p>
      </section>
    </div>
  )
}
