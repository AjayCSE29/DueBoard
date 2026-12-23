import { Building2, FlaskConical } from 'lucide-react'
import { useId } from 'react'

import { Badge } from '../../components/ui/badge'
import { Select } from '../../components/ui/input'
import { useAuth } from '../../features/auth/auth-context'
import { useWorkspace } from '../../app/workspace-context'
import { ROLE_LABELS } from '../../lib/permissions'
import { cn } from '../../lib/cn'

export function WorkspaceSelector({
  compact = false,
  className,
}: {
  compact?: boolean
  className?: string
}) {
  const auth = useAuth()
  if (auth.mode === 'demo') {
    return <DemoWorkspaceIndicator compact={compact} className={className} />
  }
  return <NormalWorkspaceSelector compact={compact} className={className} />
}

function DemoWorkspaceIndicator({
  compact,
  className,
}: {
  compact: boolean
  className: string | undefined
}) {
  return (
    <div className={cn('space-y-1.5', className)}>
      <p
        className={cn(
          'flex items-center gap-1.5 text-xs font-semibold tracking-wide text-amber-800 uppercase',
          compact && 'sr-only',
        )}
      >
        <FlaskConical aria-hidden="true" className="size-3.5" />
        Synthetic demo
      </p>
      <div className="flex min-h-9 items-center gap-2 rounded-md border border-amber-200 bg-amber-50 px-2.5 py-1.5">
        <FlaskConical aria-hidden="true" className="size-4 shrink-0 text-amber-800" />
        <span className="min-w-0 truncate text-xs font-medium text-amber-950">
          Synthetic demo workspace
        </span>
      </div>
      {compact ? null : <Badge tone="warning">Fictional data</Badge>}
    </div>
  )
}

function NormalWorkspaceSelector({
  compact,
  className,
}: {
  compact: boolean
  className: string | undefined
}) {
  const { workspaces, selectedWorkspaceId, selectedWorkspace, role, setSelectedWorkspaceId } =
    useWorkspace()
  const selectId = useId()

  return (
    <div className={cn('space-y-1.5', className)}>
      <label
        htmlFor={selectId}
        className={cn(
          'flex items-center gap-1.5 text-xs font-semibold tracking-wide text-neutral-500 uppercase',
          compact && 'sr-only',
        )}
      >
        <Building2 aria-hidden="true" className="size-3.5" />
        Workspace
      </label>
      <Select
        id={selectId}
        value={selectedWorkspaceId ?? ''}
        onChange={(event) => setSelectedWorkspaceId(event.target.value || null)}
        disabled={workspaces.length === 0}
        aria-label="Select workspace"
        className={cn(compact && 'min-h-9 py-1.5', workspaces.length === 0 && 'text-neutral-500')}
      >
        {workspaces.length === 0 ? <option value="">No workspace</option> : null}
        {workspaces.map((workspace) => (
          <option key={workspace.id} value={workspace.id}>
            {workspace.name}
          </option>
        ))}
      </Select>
      {selectedWorkspace && role ? (
        <div className="flex items-center justify-between gap-2 px-0.5">
          <span className="truncate text-xs text-neutral-500">
            {selectedWorkspace.id.slice(0, 8)}
          </span>
          <Badge tone={role === 'owner' ? 'success' : role === 'admin' ? 'info' : 'neutral'}>
            {ROLE_LABELS[role]}
          </Badge>
        </div>
      ) : null}
    </div>
  )
}
