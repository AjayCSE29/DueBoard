import {
  Archive,
  ChevronLeft,
  ChevronRight,
  Eye,
  FlaskConical,
  Pencil,
  Plus,
  RotateCcw,
  Search,
} from 'lucide-react'
import { useState, type FormEvent } from 'react'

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
import { useAuth } from '../auth/auth-context'
import { userFacingError } from '../../lib/api-client'
import { can, ROLE_LABELS, type WorkspaceRole } from '../../lib/permissions'
import type { Student, StudentListStatus } from './contracts'
import { useArchiveStudentMutation, useRestoreStudentMutation, useStudentsQuery } from './queries'
import { StudentDetailsDialog } from './student-details-dialog'
import { StudentDialog } from './student-dialog'

const PAGE_SIZE = 25

export function StudentsPage() {
  const auth = useAuth()
  if (auth.mode === 'demo') return <DemoStudentsNotice />
  return <StudentManagementPage />
}

function StudentManagementPage() {
  const { selectedWorkspaceId, role } = useWorkspace()
  if (!selectedWorkspaceId || !role) return null
  return (
    <StudentManagement key={selectedWorkspaceId} workspaceId={selectedWorkspaceId} role={role} />
  )
}

function StudentManagement({ workspaceId, role }: { workspaceId: string; role: WorkspaceRole }) {
  const { showToast } = useToast()
  const [searchInput, setSearchInput] = useState('')
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState<StudentListStatus>('active')
  const [page, setPage] = useState(1)
  const [createOpen, setCreateOpen] = useState(false)
  const [editingStudent, setEditingStudent] = useState<Student | null>(null)
  const [detailsStudentId, setDetailsStudentId] = useState<string | null>(null)
  const [archiveTarget, setArchiveTarget] = useState<Student | null>(null)

  const canManage = can(role, 'manage_students')
  const query = useStudentsQuery(workspaceId, {
    search,
    status,
    page,
    pageSize: PAGE_SIZE,
  })
  const restoreMutation = useRestoreStudentMutation(workspaceId)
  const students = query.data?.students ?? []
  const total = query.data?.total ?? 0
  const totalPages = query.data?.total_pages ?? 0

  const submitSearch = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setSearch(searchInput.trim())
    setPage(1)
  }

  const clearSearch = () => {
    setSearchInput('')
    setSearch('')
    setPage(1)
  }

  const changeStatus = (next: StudentListStatus) => {
    setStatus(next)
    setPage(1)
  }

  const clearFilters = () => {
    setSearchInput('')
    setSearch('')
    setStatus('active')
    setPage(1)
  }

  const handleCreated = () => {
    setStatus('active')
    setSearchInput('')
    setSearch('')
    setPage(1)
  }

  const requestEdit = (student: Student) => {
    setDetailsStudentId(null)
    setEditingStudent(student)
  }

  const requestArchive = (student: Student) => {
    setDetailsStudentId(null)
    setArchiveTarget(student)
  }

  const restore = async (student: Student) => {
    try {
      await restoreMutation.mutateAsync(student.id)
      showToast({
        title: 'Student restored',
        description: `${student.display_name} is active again.`,
        variant: 'success',
      })
      if (students.length === 1 && page > 1) setPage(page - 1)
    } catch (error) {
      showToast({
        title: 'Could not restore student',
        description: userFacingError(error),
        variant: 'error',
      })
    }
  }

  const showing =
    total > 0 && students.length > 0
      ? `Showing ${(page - 1) * PAGE_SIZE + 1}–${(page - 1) * PAGE_SIZE + students.length} of ${total}`
      : total > 0
        ? `${total} students`
        : 'No students'

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Student records"
        title="Students"
        description="Manage student profiles for this workspace. Fee and reconciliation workflows will use these records in later phases."
        actions={
          <>
            <StatusBadge status={role} />
            {canManage ? (
              <Button onClick={() => setCreateOpen(true)}>
                <Plus aria-hidden="true" className="size-4" />
                Add student
              </Button>
            ) : (
              <Badge tone="neutral">Read-only</Badge>
            )}
          </>
        }
      />

      <section className="border border-neutral-200 bg-white p-4 sm:p-5">
        <form
          role="search"
          onSubmit={submitSearch}
          className="flex flex-col gap-3 sm:flex-row sm:items-end"
        >
          <div className="min-w-0 flex-1">
            <Field label="Search students" htmlFor="student-search">
              <div className="flex flex-col gap-2 sm:flex-row">
                <Input
                  id="student-search"
                  value={searchInput}
                  onChange={(event) => setSearchInput(event.target.value)}
                  placeholder="Search by display name"
                  autoComplete="off"
                />
                <Button type="submit" variant="secondary" className="sm:w-auto">
                  <Search aria-hidden="true" className="size-4" />
                  Search
                </Button>
                {search || searchInput ? (
                  <Button type="button" variant="ghost" onClick={clearSearch}>
                    Clear
                  </Button>
                ) : null}
              </div>
            </Field>
          </div>
          <div className="sm:w-44">
            <Field label="Status" htmlFor="student-status">
              <Select
                id="student-status"
                value={status}
                onChange={(event) => changeStatus(event.target.value as StudentListStatus)}
              >
                <option value="active">Active</option>
                <option value="archived">Archived</option>
                <option value="all">All</option>
              </Select>
            </Field>
          </div>
        </form>
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
          <p className="text-xs text-neutral-500" aria-live="polite">
            {showing}
          </p>
          {!canManage ? (
            <p className="text-xs text-neutral-500">
              Your {ROLE_LABELS[role]} role can view students but cannot create, edit, archive or
              restore them.
            </p>
          ) : null}
        </div>
      </section>

      {query.isLoading ? (
        <StudentListSkeleton />
      ) : query.isError ? (
        <ErrorState
          title="Could not load students"
          message={userFacingError(query.error)}
          onRetry={() => void query.refetch()}
        />
      ) : students.length === 0 ? (
        <EmptyState
          title={
            search || status !== 'active' ? 'No students match these filters' : 'No students yet'
          }
          description={
            search || status !== 'active'
              ? 'Try a different name, status or clear the filters.'
              : canManage
                ? 'Add the first student record for this workspace.'
                : 'This workspace does not have any student records yet.'
          }
          action={
            search || status !== 'active' ? (
              <Button variant="secondary" onClick={clearFilters}>
                Clear filters
              </Button>
            ) : canManage ? (
              <Button onClick={() => setCreateOpen(true)}>
                <Plus aria-hidden="true" className="size-4" />
                Add student
              </Button>
            ) : undefined
          }
        />
      ) : (
        <>
          <TableWrapper>
            <Table className="min-w-[46rem]">
              <thead>
                <tr>
                  <TableHead>Student</TableHead>
                  <TableHead>Contact</TableHead>
                  <TableHead className="hidden lg:table-cell">Guardian</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead className="text-right">Actions</TableHead>
                </tr>
              </thead>
              <TableBody>
                {students.map((student) => (
                  <StudentRow
                    key={student.id}
                    student={student}
                    canManage={canManage}
                    restorePending={
                      restoreMutation.isPending && restoreMutation.variables === student.id
                    }
                    onView={() => setDetailsStudentId(student.id)}
                    onEdit={() => requestEdit(student)}
                    onArchive={() => requestArchive(student)}
                    onRestore={() => void restore(student)}
                  />
                ))}
              </TableBody>
            </Table>
          </TableWrapper>
          <nav
            aria-label="Student pagination"
            className="flex flex-wrap items-center justify-between gap-3"
          >
            <p className="text-sm text-neutral-600">
              Page {page} of {Math.max(totalPages, 1)}
            </p>
            <div className="flex gap-2">
              <Button
                variant="secondary"
                size="sm"
                onClick={() => setPage((current) => Math.max(1, current - 1))}
                disabled={page <= 1 || query.isFetching}
              >
                <ChevronLeft aria-hidden="true" className="size-4" />
                Previous
              </Button>
              <Button
                variant="secondary"
                size="sm"
                onClick={() => setPage((current) => current + 1)}
                disabled={page >= totalPages || query.isFetching}
              >
                Next
                <ChevronRight aria-hidden="true" className="size-4" />
              </Button>
            </div>
          </nav>
        </>
      )}

      <StudentDialog
        open={createOpen}
        mode="create"
        workspaceId={workspaceId}
        onClose={() => setCreateOpen(false)}
        onSaved={handleCreated}
      />
      <StudentDialog
        open={editingStudent !== null}
        mode="edit"
        workspaceId={workspaceId}
        student={editingStudent}
        onClose={() => setEditingStudent(null)}
        onSaved={() => setEditingStudent(null)}
      />
      <StudentDetailsDialog
        open={detailsStudentId !== null}
        workspaceId={workspaceId}
        studentId={detailsStudentId}
        canManage={canManage}
        onClose={() => setDetailsStudentId(null)}
        onEdit={requestEdit}
        onArchive={requestArchive}
        onRestore={(student) => {
          setDetailsStudentId(null)
          void restore(student)
        }}
      />
      <ArchiveStudentDialog
        workspaceId={workspaceId}
        student={archiveTarget}
        onClose={() => setArchiveTarget(null)}
        onArchived={() => {
          setArchiveTarget(null)
          if (students.length === 1 && page > 1) setPage(page - 1)
        }}
      />
    </div>
  )
}

function StudentRow({
  student,
  canManage,
  restorePending,
  onView,
  onEdit,
  onArchive,
  onRestore,
}: {
  student: Student
  canManage: boolean
  restorePending: boolean
  onView: () => void
  onEdit: () => void
  onArchive: () => void
  onRestore: () => void
}) {
  return (
    <TableRow>
      <TableCell>
        <button
          type="button"
          onClick={onView}
          className="text-left font-medium text-[#2E7D32] underline-offset-2 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#2E7D32]"
        >
          {student.display_name}
        </button>
        <p className="mt-0.5 text-xs text-neutral-500 lg:hidden">
          Guardian: {student.guardian_name ?? '—'}
        </p>
      </TableCell>
      <TableCell>
        <div className="space-y-0.5 text-xs text-neutral-600">
          <p className={student.contact_phone ? '' : 'text-neutral-400'}>
            {student.contact_phone ?? '—'}
          </p>
          <p className={student.contact_email ? 'break-all' : 'text-neutral-400'}>
            {student.contact_email ?? '—'}
          </p>
        </div>
      </TableCell>
      <TableCell className="hidden lg:table-cell">
        <span className="text-sm text-neutral-600">{student.guardian_name ?? '—'}</span>
      </TableCell>
      <TableCell>
        <StatusBadge status={student.status} />
      </TableCell>
      <TableCell>
        <div className="flex flex-wrap justify-end gap-1.5">
          <Button
            size="sm"
            variant="ghost"
            onClick={onView}
            aria-label={`View details for ${student.display_name}`}
          >
            <Eye aria-hidden="true" className="size-4" />
            View
          </Button>
          {canManage ? (
            <>
              <Button
                size="sm"
                variant="secondary"
                onClick={onEdit}
                aria-label={`Edit ${student.display_name}`}
              >
                <Pencil aria-hidden="true" className="size-4" />
                Edit
              </Button>
              {student.status === 'archived' ? (
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={onRestore}
                  loading={restorePending}
                  aria-label={`Restore ${student.display_name}`}
                >
                  <RotateCcw aria-hidden="true" className="size-4" />
                  Restore
                </Button>
              ) : (
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={onArchive}
                  aria-label={`Archive ${student.display_name}`}
                >
                  <Archive aria-hidden="true" className="size-4" />
                  Archive
                </Button>
              )}
            </>
          ) : null}
        </div>
      </TableCell>
    </TableRow>
  )
}

function StudentListSkeleton() {
  return (
    <div
      role="status"
      aria-label="Loading students"
      className="space-y-2 border border-neutral-200 bg-white p-4"
    >
      <Skeleton className="h-9 w-full" />
      <Skeleton className="h-11 w-full" />
      <Skeleton className="h-11 w-full" />
      <Skeleton className="h-11 w-full" />
    </div>
  )
}

function ArchiveStudentDialog({
  workspaceId,
  student,
  onClose,
  onArchived,
}: {
  workspaceId: string
  student: Student | null
  onClose: () => void
  onArchived: () => void
}) {
  const mutation = useArchiveStudentMutation(workspaceId)
  const { showToast } = useToast()
  const [errorMessage, setErrorMessage] = useState<string | null>(null)

  const close = () => {
    setErrorMessage(null)
    onClose()
  }

  const confirm = async () => {
    if (!student) return
    setErrorMessage(null)
    try {
      await mutation.mutateAsync(student.id)
      showToast({
        title: 'Student archived',
        description: `${student.display_name} is hidden from the active list. Financial history is preserved.`,
        variant: 'success',
      })
      onArchived()
    } catch (error) {
      setErrorMessage(userFacingError(error))
    }
  }

  if (!student) return null

  return (
    <Dialog
      open
      onClose={close}
      title="Archive student?"
      description={`${student.display_name} will be hidden from the default active list. Their profile and financial history are preserved.`}
      footer={
        <>
          <Button variant="secondary" onClick={close} disabled={mutation.isPending}>
            Cancel
          </Button>
          <Button variant="destructive" onClick={() => void confirm()} loading={mutation.isPending}>
            Archive student
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        <p className="text-sm leading-6 text-neutral-600">
          You can restore this student later from the Archived filter. No records are deleted.
        </p>
        {errorMessage ? (
          <p
            className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800"
            role="alert"
          >
            {errorMessage}
          </p>
        ) : null}
      </div>
    </Dialog>
  )
}

function DemoStudentsNotice() {
  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Synthetic demo"
        title="Students"
        description="The Students screen is available in normal authenticated workspaces. Demo student APIs are not implemented yet."
        actions={<Badge tone="warning">Synthetic demo</Badge>}
      />
      <section className="border border-amber-200 bg-amber-50 p-5 text-amber-950">
        <div className="flex items-start gap-3">
          <FlaskConical aria-hidden="true" className="mt-0.5 size-5 shrink-0" />
          <div className="space-y-1">
            <h2 className="text-sm font-semibold">
              Student management is unavailable in demo mode
            </h2>
            <p className="text-sm leading-6">
              This isolated synthetic session does not expose student business APIs yet. No student
              records, contact details or fabricated financial data are shown.
            </p>
          </div>
        </div>
      </section>
    </div>
  )
}
