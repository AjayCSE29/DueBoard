import { CalendarDays, Clock3, Coins, Fingerprint, FlaskConical, ShieldCheck } from 'lucide-react'

import { PageHeader } from '../../components/page-header'
import { BackendPendingState } from '../../components/states'
import { Badge } from '../../components/ui/badge'
import { useWorkspace } from '../../app/workspace-context'
import { useAuth } from '../../features/auth/auth-context'
import { formatDate, shortenId } from '../../lib/format'
import { ROLE_LABELS } from '../../lib/permissions'

export function OverviewPage() {
  const auth = useAuth()
  const { selectedWorkspace, detail, role } = useWorkspace()
  const workspace = detail ?? selectedWorkspace

  if (auth.mode === 'demo') return <DemoOverview />
  if (!workspace || !role) return null

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Workspace overview"
        title={workspace.name}
        description="Identity and workspace access are live. Financial summaries will appear only when their workspace-scoped APIs are implemented."
        actions={
          <div className="flex items-center gap-2">
            {workspace.is_demo ? <Badge tone="warning">Synthetic demo workspace</Badge> : null}
            <Badge tone={role === 'owner' ? 'success' : role === 'admin' ? 'info' : 'neutral'}>
              {ROLE_LABELS[role]}
            </Badge>
          </div>
        }
      />

      <section className="border border-neutral-200 bg-white">
        <div className="border-b border-neutral-200 px-5 py-3">
          <h2 className="text-sm font-semibold text-[#333333]">Workspace identity</h2>
        </div>
        <dl className="grid gap-4 px-5 py-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="space-y-1">
            <dt className="flex items-center gap-1.5 text-xs font-medium tracking-wide text-neutral-500 uppercase">
              <Clock3 aria-hidden="true" className="size-3.5" /> Timezone
            </dt>
            <dd className="text-sm text-[#333333]">{workspace.timezone}</dd>
          </div>
          <div className="space-y-1">
            <dt className="flex items-center gap-1.5 text-xs font-medium tracking-wide text-neutral-500 uppercase">
              <Coins aria-hidden="true" className="size-3.5" /> Currency
            </dt>
            <dd className="text-sm text-[#333333]">{workspace.currency}</dd>
          </div>
          <div className="space-y-1">
            <dt className="flex items-center gap-1.5 text-xs font-medium tracking-wide text-neutral-500 uppercase">
              <Fingerprint aria-hidden="true" className="size-3.5" /> Workspace
            </dt>
            <dd className="font-mono text-sm text-[#333333]">{shortenId(workspace.id)}</dd>
          </div>
          <div className="space-y-1">
            <dt className="flex items-center gap-1.5 text-xs font-medium tracking-wide text-neutral-500 uppercase">
              <CalendarDays aria-hidden="true" className="size-3.5" /> Created
            </dt>
            <dd className="text-sm text-[#333333]">
              {detail ? formatDate(detail.created_at) : '—'}
            </dd>
          </div>
        </dl>
      </section>

      <section className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_18rem]">
        <BackendPendingState
          area="Financial overview"
          description="Expected fees, confirmed payments, outstanding balances, overdue amounts and unmatched transactions all require endpoints that do not exist yet. This dashboard deliberately does not display synthetic totals."
        />
        <aside className="border border-neutral-200 bg-white p-5">
          <div className="flex items-center gap-2 text-[#2E7D32]">
            <ShieldCheck aria-hidden="true" className="size-5" />
            <h2 className="text-sm font-semibold">Access</h2>
          </div>
          <p className="mt-2 text-sm leading-6 text-neutral-600">
            You are signed in as <span className="font-medium">{auth.user?.email ?? 'a user'}</span>{' '}
            with the <span className="font-medium">{ROLE_LABELS[role]}</span> role.
          </p>
          <p className="mt-3 border-t border-neutral-100 pt-3 text-xs leading-5 text-neutral-500">
            Roles are resolved by the backend from workspace membership. The frontend cannot grant
            access by changing a URL or role parameter.
          </p>
        </aside>
      </section>
    </div>
  )
}

function DemoOverview() {
  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Synthetic demo"
        title="Demo workspace"
        description="This tab has an isolated synthetic session. Business-data APIs are not implemented in this phase, so no student, fee, payment or reconciliation records are loaded."
        actions={<Badge tone="warning">Synthetic demo — not real data</Badge>}
      />
      <section className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_18rem]">
        <BackendPendingState
          area="Synthetic demo data"
          description="The database contains a synthetic template, but Phase 3C does not expose demo business-data endpoints. The Overview deliberately shows no fabricated totals, balances or payment statuses."
        />
        <aside className="border border-amber-200 bg-amber-50 p-5 text-amber-950">
          <div className="flex items-center gap-2">
            <FlaskConical aria-hidden="true" className="size-5" />
            <h2 className="text-sm font-semibold">Fictional workspace</h2>
          </div>
          <p className="mt-2 text-sm leading-6">
            This session is not a normal signed-in user and has no real tenant access. Session and
            workspace identifiers are never sent to the browser.
          </p>
          <p className="mt-3 border-t border-amber-200 pt-3 text-xs leading-5">
            Use Reset demo for a fresh isolated synthetic session, or Exit demo to revoke it.
          </p>
        </aside>
      </section>
    </div>
  )
}
