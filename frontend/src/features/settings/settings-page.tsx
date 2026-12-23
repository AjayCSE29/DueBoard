import { zodResolver } from '@hookform/resolvers/zod'
import { LockKeyhole, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { useForm } from 'react-hook-form'

import { PageHeader } from '../../components/page-header'
import { EmptyState, ErrorState } from '../../components/states'
import { Badge, StatusBadge } from '../../components/ui/badge'
import { Button } from '../../components/ui/button'
import { Dialog } from '../../components/ui/dialog'
import { Field } from '../../components/ui/field'
import { Input, Select } from '../../components/ui/input'
import { Skeleton } from '../../components/ui/skeleton'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  TableWrapper,
} from '../../components/ui/table'
import { useToast } from '../../components/ui/toast-context'
import { useWorkspace } from '../../app/workspace-context'
import { useAuth } from '../../features/auth/auth-context'
import { userFacingError } from '../../lib/api-client'
import { formatDate, shortenId } from '../../lib/format'
import { can, ROLE_LABELS } from '../../lib/permissions'
import {
  addMemberInputSchema,
  workspaceRoleSchema,
  type AddMemberInput,
  type WorkspaceMember,
  type WorkspaceRole,
} from '../workspaces/contracts'
import {
  useAddMemberMutation,
  useMembersQuery,
  useRemoveMemberMutation,
  useUpdateMemberMutation,
} from '../workspaces/queries'

const ROLE_OPTIONS: WorkspaceRole[] = ['owner', 'admin', 'tutor', 'viewer']

export function SettingsPage() {
  const auth = useAuth()
  const { selectedWorkspace, detail, role } = useWorkspace()
  const workspace = detail ?? selectedWorkspace

  if (auth.mode === 'demo') return <DemoSettings />
  if (!workspace || !role) return null

  const canViewMembers = can(role, 'view_members')

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Workspace administration"
        title="Settings"
        description="Workspace identity, your role, and membership controls allowed by the backend."
        actions={<StatusBadge status={role} />}
      />

      <section className="border border-neutral-200 bg-white">
        <div className="border-b border-neutral-200 px-5 py-3">
          <h2 className="text-sm font-semibold text-[#333333]">Workspace profile</h2>
        </div>
        <dl className="grid gap-4 px-5 py-4 sm:grid-cols-2 lg:grid-cols-3">
          <ProfileItem label="Name" value={workspace.name} />
          <ProfileItem label="Workspace ID" value={shortenId(workspace.id)} mono />
          <ProfileItem label="Timezone" value={workspace.timezone} />
          <ProfileItem label="Currency" value={workspace.currency} />
          <ProfileItem label="Your role" value={ROLE_LABELS[role]} />
          <ProfileItem label="Created" value={detail ? formatDate(detail.created_at) : '—'} />
        </dl>
        <div className="border-t border-neutral-100 px-5 py-3">
          <p className="text-xs leading-5 text-neutral-500">
            {role === 'owner'
              ? 'Workspace profile editing is not connected to a backend endpoint yet. Only owners will be able to change settings when that endpoint exists.'
              : 'Workspace settings are managed by owners. Your role cannot change workspace settings or memberships.'}
          </p>
        </div>
      </section>

      {canViewMembers ? (
        <MembersSection
          workspaceId={workspace.id}
          role={role}
          canManage={can(role, 'manage_members')}
        />
      ) : (
        <section className="border border-neutral-200 bg-white p-5">
          <div className="flex items-start gap-3">
            <LockKeyhole aria-hidden="true" className="mt-0.5 size-5 text-neutral-500" />
            <div className="space-y-1">
              <h2 className="text-sm font-semibold text-[#333333]">Member list restricted</h2>
              <p className="text-sm leading-6 text-neutral-600">
                Your role can use workspace operations but cannot view the member list. Only owners
                and admins can read it; only owners can change membership.
              </p>
            </div>
          </div>
        </section>
      )}
    </div>
  )
}

function ProfileItem({
  label,
  value,
  mono = false,
}: {
  label: string
  value: string
  mono?: boolean
}) {
  return (
    <div className="space-y-1">
      <dt className="text-xs font-medium tracking-wide text-neutral-500 uppercase">{label}</dt>
      <dd className={mono ? 'font-mono text-sm text-[#333333]' : 'text-sm text-[#333333]'}>
        {value}
      </dd>
    </div>
  )
}

function MembersSection({
  workspaceId,
  role,
  canManage,
}: {
  workspaceId: string
  role: WorkspaceRole
  canManage: boolean
}) {
  const membersQuery = useMembersQuery(workspaceId, true)

  return (
    <section className="space-y-4">
      <div className="border border-neutral-200 bg-white">
        <div className="flex flex-col gap-2 border-b border-neutral-200 px-5 py-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-sm font-semibold text-[#333333]">Members</h2>
            <p className="text-xs text-neutral-500">
              {ROLE_LABELS[role]} access.{' '}
              {canManage ? 'You can manage membership.' : 'Read-only member visibility.'}
            </p>
          </div>
          <Badge tone={canManage ? 'success' : 'neutral'}>
            {canManage ? 'Owner controls' : 'Read-only'}
          </Badge>
        </div>

        {membersQuery.isLoading ? (
          <div className="space-y-2 p-4">
            <Skeleton className="h-9 w-full" />
            <Skeleton className="h-9 w-full" />
          </div>
        ) : membersQuery.isError ? (
          <div className="p-4">
            <ErrorState
              title="Could not load members"
              message={userFacingError(membersQuery.error)}
              onRetry={() => void membersQuery.refetch()}
            />
          </div>
        ) : (membersQuery.data?.members.length ?? 0) === 0 ? (
          <div className="p-4">
            <EmptyState
              title="No members returned"
              description="The workspace should always have at least one owner. Refresh to try again."
            />
          </div>
        ) : (
          <MemberTable
            workspaceId={workspaceId}
            members={membersQuery.data?.members ?? []}
            canManage={canManage}
          />
        )}
      </div>

      {canManage ? (
        <AddMemberPanel workspaceId={workspaceId} />
      ) : (
        <p className="text-xs leading-5 text-neutral-500">
          Admins may read the member list but cannot add, remove, promote, demote, or change owner
          privileges. The API and database enforce the same restriction.
        </p>
      )}
    </section>
  )
}

function MemberTable({
  workspaceId,
  members,
  canManage,
}: {
  workspaceId: string
  members: WorkspaceMember[]
  canManage: boolean
}) {
  return (
    <TableWrapper className="border-0">
      <Table className="min-w-0 md:min-w-[36rem]">
        <thead>
          <tr>
            <TableHead>Member</TableHead>
            <TableHead>Role</TableHead>
            <TableHead className="hidden md:table-cell">Joined</TableHead>
            {canManage ? <TableHead className="text-right">Actions</TableHead> : null}
          </tr>
        </thead>
        <TableBody>
          {members.map((member) => (
            <MemberRow
              key={member.id}
              workspaceId={workspaceId}
              member={member}
              canManage={canManage}
            />
          ))}
        </TableBody>
      </Table>
    </TableWrapper>
  )
}

function MemberRow({
  workspaceId,
  member,
  canManage,
}: {
  workspaceId: string
  member: WorkspaceMember
  canManage: boolean
}) {
  const [roleDraft, setRoleDraft] = useState<WorkspaceRole | null>(null)
  const [confirmRemove, setConfirmRemove] = useState(false)
  const updateMutation = useUpdateMemberMutation(workspaceId)
  const removeMutation = useRemoveMemberMutation(workspaceId)
  const { showToast } = useToast()
  const nextRole = roleDraft ?? member.role

  const saveRole = async () => {
    try {
      await updateMutation.mutateAsync({ memberId: member.id, role: nextRole })
      setRoleDraft(null)
      showToast({ title: 'Member role updated', variant: 'success' })
    } catch (error) {
      showToast({
        title: 'Could not update member',
        description: userFacingError(error),
        variant: 'error',
      })
    }
  }

  const removeMember = async () => {
    try {
      await removeMutation.mutateAsync(member.id)
      setConfirmRemove(false)
      showToast({ title: 'Member removed', variant: 'success' })
    } catch (error) {
      showToast({
        title: 'Could not remove member',
        description: userFacingError(error),
        variant: 'error',
      })
    }
  }

  return (
    <>
      <TableRow>
        <TableCell>
          <div className="space-y-0.5">
            <p className="font-mono text-xs text-[#333333]">{shortenId(member.user_id)}</p>
            <p className="hidden text-[11px] break-all text-neutral-500 sm:block">
              {member.user_id}
            </p>
          </div>
        </TableCell>
        <TableCell>
          <StatusBadge status={member.role} />
        </TableCell>
        <TableCell className="hidden whitespace-nowrap text-xs text-neutral-500 md:table-cell">
          {formatDate(member.created_at)}
        </TableCell>
        {canManage ? (
          <TableCell>
            <div className="flex flex-col items-stretch gap-1 sm:flex-row sm:flex-wrap sm:items-center sm:justify-end sm:gap-2">
              <label className="sr-only" htmlFor={`role-${member.id}`}>
                Role for {member.user_id}
              </label>
              <Select
                id={`role-${member.id}`}
                value={nextRole}
                onChange={(event) => setRoleDraft(workspaceRoleSchema.parse(event.target.value))}
                className="min-h-8 w-full py-1 text-xs sm:w-28"
              >
                {ROLE_OPTIONS.map((role) => (
                  <option key={role} value={role}>
                    {ROLE_LABELS[role]}
                  </option>
                ))}
              </Select>
              <Button
                size="sm"
                variant="secondary"
                onClick={() => void saveRole()}
                disabled={nextRole === member.role}
                loading={updateMutation.isPending}
              >
                Update
              </Button>
              <Button
                size="sm"
                variant="ghost"
                onClick={() => setConfirmRemove(true)}
                aria-label={`Remove member ${shortenId(member.user_id)}`}
              >
                <Trash2 aria-hidden="true" className="size-4" />
              </Button>
            </div>
          </TableCell>
        ) : null}
      </TableRow>
      <Dialog
        open={confirmRemove}
        onClose={() => setConfirmRemove(false)}
        title="Remove workspace member?"
        description={`${shortenId(member.user_id)} will lose access to this workspace. This action is audited.`}
        footer={
          <>
            <Button variant="secondary" onClick={() => setConfirmRemove(false)}>
              Cancel
            </Button>
            <Button
              variant="destructive"
              onClick={() => void removeMember()}
              loading={removeMutation.isPending}
            >
              Remove member
            </Button>
          </>
        }
      >
        <p className="text-sm leading-6 text-neutral-600">
          The backend prevents removing the last owner. Financial history is not deleted by
          membership changes.
        </p>
      </Dialog>
    </>
  )
}

function AddMemberPanel({ workspaceId }: { workspaceId: string }) {
  const mutation = useAddMemberMutation(workspaceId)
  const { showToast } = useToast()
  const {
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<AddMemberInput>({
    resolver: zodResolver(addMemberInputSchema),
    defaultValues: { user_id: '', role: 'tutor' },
  })

  const onSubmit = handleSubmit(async (values) => {
    try {
      await mutation.mutateAsync(values)
      reset({ user_id: '', role: 'tutor' })
      showToast({ title: 'Member added', variant: 'success' })
    } catch (error) {
      showToast({
        title: 'Could not add member',
        description: userFacingError(error),
        variant: 'error',
      })
    }
  })

  return (
    <div className="border border-neutral-200 bg-white p-5">
      <h2 className="text-sm font-semibold text-[#333333]">Add an existing user</h2>
      <p className="mt-1 text-xs leading-5 text-neutral-500">
        The current backend accepts an existing Supabase user UUID. Email invitations are not
        implemented yet; this form does not pretend to send one.
      </p>
      <form
        onSubmit={(event) => void onSubmit(event)}
        className="mt-4 grid gap-3 lg:grid-cols-[minmax(0,1fr)_10rem_auto] lg:items-start"
        noValidate
      >
        <Field
          label="Existing user UUID"
          htmlFor="member-user-id"
          error={errors.user_id?.message}
          hint="UUID of an authenticated DueBoard user"
        >
          <Input
            id="member-user-id"
            placeholder="00000000-0000-0000-0000-000000000000"
            autoComplete="off"
            aria-invalid={Boolean(errors.user_id)}
            {...register('user_id')}
          />
        </Field>
        <Field label="Role" htmlFor="member-role" error={errors.role?.message}>
          <Select id="member-role" {...register('role')}>
            {ROLE_OPTIONS.map((role) => (
              <option key={role} value={role}>
                {ROLE_LABELS[role]}
              </option>
            ))}
          </Select>
        </Field>
        <div className="lg:pt-7">
          <Button type="submit" loading={mutation.isPending} className="w-full lg:w-auto">
            Add member
          </Button>
        </div>
      </form>
    </div>
  )
}

function DemoSettings() {
  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Synthetic demo"
        title="Settings"
        description="Workspace settings and membership are intentionally unavailable in the synthetic demo."
        actions={<Badge tone="warning">Synthetic demo</Badge>}
      />
      <section className="border border-amber-200 bg-amber-50 p-5 text-amber-950">
        <div className="flex items-start gap-3">
          <LockKeyhole aria-hidden="true" className="mt-0.5 size-5 shrink-0" />
          <div className="space-y-1">
            <h2 className="text-sm font-semibold">No member or workspace administration</h2>
            <p className="text-sm leading-6">
              A demo visitor is not a normal authenticated user and has no workspace membership.
              Member lists, invitations and workspace settings are not available in this mode.
            </p>
          </div>
        </div>
      </section>
    </div>
  )
}
