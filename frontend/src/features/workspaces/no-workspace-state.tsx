import { Building2 } from 'lucide-react'
import { useNavigate } from 'react-router-dom'

import { PageHeader } from '../../components/page-header'
import { CreateWorkspaceForm } from './create-workspace-form'

export function NoWorkspaceState() {
  const navigate = useNavigate()
  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Workspace setup"
        title="Create your first workspace"
        description="A workspace holds your students, fee records, and reconciliation review queue. You are the owner of any workspace you create."
      />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_18rem]">
        <div className="border border-neutral-200 bg-white p-5 sm:p-6">
          <CreateWorkspaceForm onCreated={() => void navigate('/overview')} />
        </div>
        <aside className="border border-neutral-200 bg-white p-5">
          <div className="flex items-center gap-2 text-[#2E7D32]">
            <Building2 aria-hidden="true" className="size-5" />
            <h2 className="text-sm font-semibold">What happens next</h2>
          </div>
          <ul className="mt-3 space-y-2 text-sm leading-6 text-neutral-600">
            <li>You become the workspace owner.</li>
            <li>Student and fee tools unlock after their backend APIs land.</li>
            <li>Only owners can manage workspace members.</li>
          </ul>
        </aside>
      </div>
    </div>
  )
}
