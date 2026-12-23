import { Archive, Pencil, RotateCcw } from 'lucide-react'

import { ErrorState } from '../../components/states'
import { Badge, StatusBadge } from '../../components/ui/badge'
import { Button } from '../../components/ui/button'
import { Dialog } from '../../components/ui/dialog'
import { Skeleton } from '../../components/ui/skeleton'
import { userFacingError } from '../../lib/api-client'
import { formatDateTime } from '../../lib/format'
import type { Student } from './contracts'
import { useStudentQuery } from './queries'

function displayValue(value: string | null): string {
  return value && value.trim() !== '' ? value : '—'
}

export function StudentDetailsDialog({
  open,
  workspaceId,
  studentId,
  canManage,
  onClose,
  onEdit,
  onArchive,
  onRestore,
}: {
  open: boolean
  workspaceId: string
  studentId: string | null
  canManage: boolean
  onClose: () => void
  onEdit: (student: Student) => void
  onArchive: (student: Student) => void
  onRestore: (student: Student) => void
}) {
  const query = useStudentQuery(workspaceId, studentId, open)
  const student = query.data ?? null

  if (!open) return null

  return (
    <Dialog
      open
      onClose={onClose}
      title={student?.display_name ?? 'Student details'}
      description="Profile and contact information for this student."
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            Close
          </Button>
          {canManage && student ? (
            <>
              <Button variant="secondary" onClick={() => onEdit(student)}>
                <Pencil aria-hidden="true" className="size-4" />
                Edit
              </Button>
              {student.status === 'archived' ? (
                <Button variant="primary" onClick={() => onRestore(student)}>
                  <RotateCcw aria-hidden="true" className="size-4" />
                  Restore
                </Button>
              ) : (
                <Button variant="secondary" onClick={() => onArchive(student)}>
                  <Archive aria-hidden="true" className="size-4" />
                  Archive
                </Button>
              )}
            </>
          ) : null}
        </>
      }
    >
      {query.isLoading ? (
        <div className="space-y-3" role="status" aria-label="Loading student">
          <Skeleton className="h-5 w-48" />
          <Skeleton className="h-5 w-full" />
          <Skeleton className="h-5 w-2/3" />
          <Skeleton className="h-20 w-full" />
        </div>
      ) : query.isError ? (
        <ErrorState
          title="Could not load student"
          message={userFacingError(query.error)}
          onRetry={() => void query.refetch()}
        />
      ) : student ? (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={student.status} />
            {student.archived_at ? (
              <Badge tone="neutral">Archived {formatDateTime(student.archived_at)}</Badge>
            ) : null}
          </div>
          <dl className="grid gap-4 sm:grid-cols-2">
            <Detail label="Phone" value={displayValue(student.contact_phone)} />
            <Detail label="Email" value={displayValue(student.contact_email)} breakAll />
            <Detail label="Guardian" value={displayValue(student.guardian_name)} />
            <Detail label="Created" value={formatDateTime(student.created_at)} />
            <Detail label="Last updated" value={formatDateTime(student.updated_at)} />
            <Detail
              label="Archived"
              value={student.archived_at ? formatDateTime(student.archived_at) : '—'}
            />
          </dl>
          <div className="space-y-1">
            <p className="text-xs font-medium tracking-wide text-neutral-500 uppercase">Notes</p>
            <p className="border border-neutral-200 bg-neutral-50 px-3 py-2 text-sm leading-6 whitespace-pre-wrap text-[#333333]">
              {displayValue(student.notes)}
            </p>
          </div>
        </div>
      ) : null}
    </Dialog>
  )
}

function Detail({
  label,
  value,
  breakAll = false,
}: {
  label: string
  value: string
  breakAll?: boolean
}) {
  return (
    <div className="space-y-1">
      <dt className="text-xs font-medium tracking-wide text-neutral-500 uppercase">{label}</dt>
      <dd className={breakAll ? 'text-sm break-all text-[#333333]' : 'text-sm text-[#333333]'}>
        {value}
      </dd>
    </div>
  )
}
