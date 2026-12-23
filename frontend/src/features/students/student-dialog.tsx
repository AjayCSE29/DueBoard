import { useState } from 'react'

import { Dialog } from '../../components/ui/dialog'
import { useToast } from '../../components/ui/toast-context'
import { userFacingError } from '../../lib/api-client'
import {
  toCreateStudentInput,
  toUpdateStudentInput,
  type Student,
  type StudentFormValues,
} from './contracts'
import { StudentForm } from './student-form'
import { useCreateStudentMutation, useUpdateStudentMutation } from './queries'

const FORM_ID = 'student-form'

export function StudentDialog({
  open,
  mode,
  workspaceId,
  student,
  onClose,
  onSaved,
}: {
  open: boolean
  mode: 'create' | 'edit'
  workspaceId: string
  student?: Student | null
  onClose: () => void
  onSaved: (student: Student, mode: 'create' | 'edit') => void
}) {
  const { showToast } = useToast()
  const createMutation = useCreateStudentMutation(workspaceId)
  const updateMutation = useUpdateStudentMutation(workspaceId)
  const [formError, setFormError] = useState<string | null>(null)
  const pending = createMutation.isPending || updateMutation.isPending

  const close = () => {
    setFormError(null)
    onClose()
  }

  const submit = async (values: StudentFormValues) => {
    setFormError(null)
    try {
      if (mode === 'create') {
        const created = await createMutation.mutateAsync(toCreateStudentInput(values))
        showToast({
          title: 'Student added',
          description: 'The student is now in the active student list.',
          variant: 'success',
        })
        onSaved(created, 'create')
        close()
        return
      }

      if (!student) throw new Error('A student is required for editing.')
      const patch = toUpdateStudentInput(values, student)
      if (Object.keys(patch).length === 0) {
        showToast({ title: 'No changes to save', variant: 'info' })
        close()
        return
      }
      const updated = await updateMutation.mutateAsync({ studentId: student.id, patch })
      showToast({ title: 'Student updated', variant: 'success' })
      onSaved(updated, 'edit')
      close()
    } catch (error) {
      const message = userFacingError(error)
      setFormError(message)
      showToast({
        title: mode === 'create' ? 'Could not add student' : 'Could not update student',
        description: message,
        variant: 'error',
      })
    }
  }

  if (!open) return null

  return (
    <Dialog
      open
      onClose={close}
      title={mode === 'create' ? 'Add student' : 'Edit student'}
      description={
        mode === 'create'
          ? 'Create a student record in this workspace. Only the display name is required.'
          : 'Update this student profile. Clearing an optional field sends an explicit empty value.'
      }
    >
      <StudentForm
        key={student?.id ?? 'create'}
        student={mode === 'edit' ? (student ?? null) : null}
        formId={FORM_ID}
        pending={pending}
        errorMessage={formError ?? undefined}
        onCancel={close}
        onSubmit={(values) => void submit(values)}
      />
    </Dialog>
  )
}
