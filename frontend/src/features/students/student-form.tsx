import { zodResolver } from '@hookform/resolvers/zod'
import { useForm } from 'react-hook-form'

import { Button } from '../../components/ui/button'
import { Field } from '../../components/ui/field'
import { Input, Textarea } from '../../components/ui/input'
import {
  studentFormSchema,
  studentFormValues,
  type Student,
  type StudentFormValues,
} from './contracts'

export function StudentForm({
  student,
  formId,
  pending,
  errorMessage,
  onCancel,
  onSubmit,
}: {
  student?: Student | null
  formId: string
  pending: boolean
  errorMessage?: string | undefined
  onCancel: () => void
  onSubmit: (values: StudentFormValues) => void
}) {
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<StudentFormValues>({
    resolver: zodResolver(studentFormSchema),
    defaultValues: studentFormValues(student),
  })

  return (
    <form
      id={formId}
      onSubmit={(event) => void handleSubmit(onSubmit)(event)}
      className="space-y-4"
      noValidate
    >
      <Field
        label="Display name"
        htmlFor="student-display-name"
        error={errors.display_name?.message}
      >
        <Input
          id="student-display-name"
          autoComplete="name"
          placeholder="e.g. Aarav Sharma"
          aria-invalid={Boolean(errors.display_name)}
          aria-describedby={errors.display_name ? 'student-display-name-error' : undefined}
          {...register('display_name')}
        />
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Phone" htmlFor="student-phone" error={errors.contact_phone?.message}>
          <Input
            id="student-phone"
            type="tel"
            autoComplete="tel"
            placeholder="+91 98765 43210"
            aria-invalid={Boolean(errors.contact_phone)}
            aria-describedby={errors.contact_phone ? 'student-phone-error' : undefined}
            {...register('contact_phone')}
          />
        </Field>
        <Field label="Email" htmlFor="student-email" error={errors.contact_email?.message}>
          <Input
            id="student-email"
            type="email"
            autoComplete="email"
            placeholder="student@example.com"
            aria-invalid={Boolean(errors.contact_email)}
            aria-describedby={errors.contact_email ? 'student-email-error' : undefined}
            {...register('contact_email')}
          />
        </Field>
      </div>
      <Field label="Guardian name" htmlFor="student-guardian" error={errors.guardian_name?.message}>
        <Input
          id="student-guardian"
          autoComplete="off"
          placeholder="Optional guardian name"
          aria-invalid={Boolean(errors.guardian_name)}
          aria-describedby={errors.guardian_name ? 'student-guardian-error' : undefined}
          {...register('guardian_name')}
        />
      </Field>
      <Field label="Notes" htmlFor="student-notes" error={errors.notes?.message}>
        <Textarea
          id="student-notes"
          rows={4}
          placeholder="Optional notes about this student"
          aria-invalid={Boolean(errors.notes)}
          aria-describedby={errors.notes ? 'student-notes-error' : undefined}
          {...register('notes')}
        />
      </Field>
      {errorMessage ? (
        <p
          className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800"
          role="alert"
        >
          {errorMessage}
        </p>
      ) : null}
      <div className="flex flex-wrap justify-end gap-2 border-t border-neutral-200 pt-4">
        <Button type="button" variant="secondary" onClick={onCancel} disabled={pending}>
          Cancel
        </Button>
        <Button type="submit" loading={pending}>
          Save student
        </Button>
      </div>
    </form>
  )
}
