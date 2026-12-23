import { z } from 'zod'

const EMAIL_PATTERN = /^[^@\s]+@[^@\s]+\.[^@\s]+$/
const PHONE_PATTERN = /^\+?[0-9()\-\s]+$/

export function isValidPhone(value: string): boolean {
  if (!PHONE_PATTERN.test(value)) return false
  let digits = 0
  for (const character of value) {
    if (character >= '0' && character <= '9') digits += 1
  }
  return digits >= 3
}

export const studentStatusSchema = z.enum(['active', 'archived'])
export const studentListStatusSchema = z.enum(['active', 'archived', 'all'])

export const studentSchema = z.object({
  id: z.string().uuid(),
  workspace_id: z.string().uuid(),
  display_name: z.string(),
  status: studentStatusSchema,
  contact_phone: z.string().nullable(),
  contact_email: z.string().nullable(),
  guardian_name: z.string().nullable(),
  notes: z.string().nullable(),
  archived_at: z.string().nullable(),
  created_at: z.string(),
  updated_at: z.string(),
})

export const studentListResponseSchema = z.object({
  students: z.array(studentSchema),
  total: z.number().int().nonnegative(),
  page: z.number().int().positive(),
  page_size: z.number().int().positive(),
  total_pages: z.number().int().nonnegative(),
})

export const studentFormSchema = z.object({
  display_name: z
    .string()
    .trim()
    .min(1, 'Display name is required.')
    .max(120, 'Use 120 characters or fewer.'),
  contact_phone: z
    .string()
    .trim()
    .max(32, 'Use 32 characters or fewer.')
    .refine((value) => value === '' || isValidPhone(value), 'Enter a valid phone number.'),
  contact_email: z
    .string()
    .trim()
    .max(254, 'Use 254 characters or fewer.')
    .refine((value) => value === '' || EMAIL_PATTERN.test(value), 'Enter a valid email address.'),
  guardian_name: z.string().trim().max(120, 'Use 120 characters or fewer.'),
  notes: z.string().trim().max(4000, 'Use 4,000 characters or fewer.'),
})

const displayNameInputSchema = z
  .string()
  .trim()
  .min(1, 'Display name is required.')
  .max(120, 'Use 120 characters or fewer.')
const phoneInputSchema = z
  .string()
  .trim()
  .max(32, 'Use 32 characters or fewer.')
  .refine(isValidPhone, 'Enter a valid phone number with at least three digits.')
  .nullable()
const emailInputSchema = z
  .string()
  .trim()
  .max(254, 'Use 254 characters or fewer.')
  .refine((value) => EMAIL_PATTERN.test(value), 'Enter a valid email address.')
  .nullable()
const guardianInputSchema = z.string().trim().max(120, 'Use 120 characters or fewer.').nullable()
const notesInputSchema = z.string().trim().max(4000, 'Use 4,000 characters or fewer.').nullable()

export const createStudentInputSchema = z
  .object({
    display_name: displayNameInputSchema,
    contact_phone: phoneInputSchema,
    contact_email: emailInputSchema,
    guardian_name: guardianInputSchema,
    notes: notesInputSchema,
  })
  .strict()

export const updateStudentInputSchema = z
  .object({
    display_name: displayNameInputSchema.optional(),
    contact_phone: phoneInputSchema.optional(),
    contact_email: emailInputSchema.optional(),
    guardian_name: guardianInputSchema.optional(),
    notes: notesInputSchema.optional(),
  })
  .strict()

export type StudentStatus = z.infer<typeof studentStatusSchema>
export type StudentListStatus = z.infer<typeof studentListStatusSchema>
export type Student = z.infer<typeof studentSchema>
export type StudentListResponse = z.infer<typeof studentListResponseSchema>
export type StudentFormValues = z.infer<typeof studentFormSchema>
export type CreateStudentInput = z.infer<typeof createStudentInputSchema>
export type UpdateStudentInput = z.infer<typeof updateStudentInputSchema>

export interface StudentListParams {
  search: string
  status: StudentListStatus
  page: number
  pageSize: number
}

function optionalValue(value: string): string | null {
  const trimmed = value.trim()
  return trimmed === '' ? null : trimmed
}

export function studentFormValues(student?: Student | null): StudentFormValues {
  return {
    display_name: student?.display_name ?? '',
    contact_phone: student?.contact_phone ?? '',
    contact_email: student?.contact_email ?? '',
    guardian_name: student?.guardian_name ?? '',
    notes: student?.notes ?? '',
  }
}

export function toCreateStudentInput(values: StudentFormValues): CreateStudentInput {
  return createStudentInputSchema.parse({
    display_name: values.display_name,
    contact_phone: optionalValue(values.contact_phone),
    contact_email: optionalValue(values.contact_email),
    guardian_name: optionalValue(values.guardian_name),
    notes: optionalValue(values.notes),
  })
}

export function toUpdateStudentInput(
  values: StudentFormValues,
  student: Student,
): UpdateStudentInput {
  const patch: UpdateStudentInput = {}
  const displayName = values.display_name.trim()
  if (displayName !== student.display_name) patch.display_name = displayName

  const phone = optionalValue(values.contact_phone)
  if (phone !== student.contact_phone) patch.contact_phone = phone

  const email = optionalValue(values.contact_email)
  if (email !== student.contact_email) patch.contact_email = email

  const guardian = optionalValue(values.guardian_name)
  if (guardian !== student.guardian_name) patch.guardian_name = guardian

  const notes = optionalValue(values.notes)
  if (notes !== student.notes) patch.notes = notes

  return updateStudentInputSchema.parse(patch)
}
