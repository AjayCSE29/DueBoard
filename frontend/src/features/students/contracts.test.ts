import { describe, expect, it } from 'vitest'

import {
  createStudentInputSchema,
  studentFormSchema,
  studentListResponseSchema,
  studentSchema,
  toCreateStudentInput,
  toUpdateStudentInput,
} from './contracts'
import { TEST_WORKSPACE_ID } from '../../test/test-contexts'
import type { Student } from './contracts'

const student: Student = {
  id: '88888888-8888-4888-8888-888888888888',
  workspace_id: TEST_WORKSPACE_ID,
  display_name: 'Aarav Sharma',
  status: 'active',
  contact_phone: '+91 98765 43210',
  contact_email: 'aarav@example.test',
  guardian_name: 'Guardian',
  notes: 'Note',
  archived_at: null,
  created_at: '2026-01-01T00:00:00+00:00',
  updated_at: '2026-01-02T00:00:00+00:00',
}

describe('student contracts', () => {
  it('validates a list response and rejects invalid statuses', () => {
    const response = {
      students: [student],
      total: 1,
      page: 1,
      page_size: 25,
      total_pages: 1,
    }
    expect(studentListResponseSchema.parse(response)).toEqual(response)
    expect(studentSchema.safeParse({ ...student, status: 'deleted' }).success).toBe(false)
  })

  it('trims form values and validates phone formats', () => {
    const values = studentFormSchema.parse({
      display_name: '  Aarav  ',
      contact_phone: '  +91 98765 43210  ',
      contact_email: '  aarav@example.test  ',
      guardian_name: '  Guardian  ',
      notes: '  note  ',
    })
    expect(values).toEqual({
      display_name: 'Aarav',
      contact_phone: '+91 98765 43210',
      contact_email: 'aarav@example.test',
      guardian_name: 'Guardian',
      notes: 'note',
    })

    for (const phone of ['+++', '---', '()', '+12', 'call-me']) {
      expect(
        studentFormSchema.safeParse({
          ...values,
          contact_phone: phone,
        }).success,
      ).toBe(false)
    }
  })

  it('converts empty optional form values to explicit null create fields', () => {
    const input = toCreateStudentInput({
      display_name: '  Aarav  ',
      contact_phone: '   ',
      contact_email: '',
      guardian_name: '  ',
      notes: '  ',
    })
    expect(input).toEqual({
      display_name: 'Aarav',
      contact_phone: null,
      contact_email: null,
      guardian_name: null,
      notes: null,
    })
  })

  it('builds an update patch containing only changed fields and explicit null clears', () => {
    expect(
      toUpdateStudentInput(
        {
          display_name: student.display_name,
          contact_phone: '   ',
          contact_email: student.contact_email ?? '',
          guardian_name: student.guardian_name ?? '',
          notes: student.notes ?? '',
        },
        student,
      ),
    ).toEqual({ contact_phone: null })

    expect(
      toUpdateStudentInput(
        {
          display_name: 'Aarav Sharma',
          contact_phone: student.contact_phone ?? '',
          contact_email: student.contact_email ?? '',
          guardian_name: student.guardian_name ?? '',
          notes: student.notes ?? '',
        },
        student,
      ),
    ).toEqual({})
  })

  it('rejects unknown create fields and invalid optional values', () => {
    const base = {
      display_name: 'Aarav',
      contact_phone: null,
      contact_email: null,
      guardian_name: null,
      notes: null,
    }
    expect(createStudentInputSchema.safeParse(base).success).toBe(true)
    expect(
      createStudentInputSchema.safeParse({ ...base, workspace_id: TEST_WORKSPACE_ID }).success,
    ).toBe(false)
    expect(createStudentInputSchema.safeParse({ ...base, contact_phone: '+++' }).success).toBe(
      false,
    )
    expect(
      createStudentInputSchema.safeParse({ ...base, contact_email: 'not-an-email' }).success,
    ).toBe(false)
  })
})
