import { zodResolver } from '@hookform/resolvers/zod'
import { useForm } from 'react-hook-form'

import { useToast } from '../../components/ui/toast-context'
import { useWorkspace } from '../../app/workspace-context'
import { userFacingError } from '../../lib/api-client'
import { Button } from '../../components/ui/button'
import { Field } from '../../components/ui/field'
import { Input, Select } from '../../components/ui/input'
import { createWorkspaceInputSchema, type CreateWorkspaceInput } from './contracts'
import { useCreateWorkspaceMutation } from './queries'

const TIMEZONES = [
  'Asia/Kolkata',
  'Asia/Dubai',
  'Asia/Singapore',
  'Europe/London',
  'America/New_York',
  'Australia/Sydney',
]

export function CreateWorkspaceForm({ onCreated }: { onCreated?: () => void }) {
  const mutation = useCreateWorkspaceMutation()
  const { setSelectedWorkspaceId } = useWorkspace()
  const { showToast } = useToast()
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<CreateWorkspaceInput>({
    resolver: zodResolver(createWorkspaceInputSchema),
    defaultValues: { name: '', timezone: 'Asia/Kolkata' },
  })

  const onSubmit = handleSubmit(async (values) => {
    try {
      const created = await mutation.mutateAsync(values)
      setSelectedWorkspaceId(created.id)
      showToast({
        title: 'Workspace created',
        description: `${created.name} is ready.`,
        variant: 'success',
      })
      onCreated?.()
    } catch (error) {
      showToast({
        title: 'Could not create workspace',
        description: userFacingError(error),
        variant: 'error',
      })
    }
  })

  return (
    <form onSubmit={(event) => void onSubmit(event)} className="max-w-lg space-y-4" noValidate>
      <Field label="Workspace name" htmlFor="workspace-name" error={errors.name?.message}>
        <Input
          id="workspace-name"
          autoComplete="organization"
          placeholder="e.g. Sharma Tuition Centre"
          aria-invalid={Boolean(errors.name)}
          aria-describedby={errors.name ? 'workspace-name-error' : undefined}
          {...register('name')}
        />
      </Field>
      <Field label="Timezone" htmlFor="workspace-timezone" error={errors.timezone?.message}>
        <Select id="workspace-timezone" {...register('timezone')}>
          {TIMEZONES.map((timezone) => (
            <option key={timezone} value={timezone}>
              {timezone}
            </option>
          ))}
        </Select>
      </Field>
      {mutation.isError ? (
        <p className="text-sm text-red-700" role="alert">
          {userFacingError(mutation.error)}
        </p>
      ) : null}
      <Button type="submit" loading={mutation.isPending}>
        Create workspace
      </Button>
    </form>
  )
}
