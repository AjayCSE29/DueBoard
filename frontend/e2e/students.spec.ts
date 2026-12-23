import { expect, test, type Page } from '@playwright/test'

import {
  installApi,
  SECOND_WORKSPACE_ID,
  seedSession,
  STUDENT_ID,
  WORKSPACE_ID,
  type StudentRecord,
} from './helpers'

const EVIDENCE = '../docs/evidence/phase4b'

function workspace(
  name: string,
  id: string,
  role: 'owner' | 'admin' | 'tutor' | 'viewer' = 'owner',
) {
  return {
    id,
    name,
    role,
    timezone: 'Asia/Kolkata',
    currency: 'INR',
    is_demo: false,
    created_at: '2026-01-01T00:00:00+00:00',
  }
}

function student(
  workspaceId: string,
  id: string,
  displayName: string,
  overrides: Partial<StudentRecord> = {},
): StudentRecord {
  return {
    id,
    workspace_id: workspaceId,
    display_name: displayName,
    status: 'active',
    contact_phone: null,
    contact_email: null,
    guardian_name: null,
    notes: null,
    archived_at: null,
    created_at: '2026-01-01T00:00:00+00:00',
    updated_at: '2026-01-02T00:00:00+00:00',
    ...overrides,
  }
}

async function openStudents(
  page: Page,
  options: Parameters<typeof installApi>[1] = {},
): Promise<Awaited<ReturnType<typeof installApi>>> {
  await seedSession(page)
  const state = await installApi(page, options)
  await page.goto('/students')
  await expect(page.getByRole('heading', { name: 'Students', exact: true })).toBeVisible()
  return state
}

async function expectNoHorizontalOverflow(page: Page) {
  const overflow = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    innerWidth: window.innerWidth,
  }))
  expect(overflow.scrollWidth).toBeLessThanOrEqual(overflow.innerWidth + 1)
}

test.describe('student management', () => {
  test('lists active students and searches with the real UI flow', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 })
    await openStudents(page)

    await expect(page.getByText('Aarav Sharma')).toBeVisible()
    await expect(page.getByText('Diya Patel')).toHaveCount(0)

    await page.getByLabel('Search students').fill('aar')
    await page.getByRole('button', { name: 'Search' }).click()
    await expect(page.getByText('Aarav Sharma')).toBeVisible()
    await expect(page.getByText('Showing 1–1 of 1')).toBeVisible()

    await page.getByLabel('Search students').fill('missing')
    await page.getByRole('button', { name: 'Search' }).click()
    await expect(page.getByText('No students match these filters')).toBeVisible()
    await page.getByRole('button', { name: 'Clear filters' }).click()
    await expect(page.getByText('Aarav Sharma')).toBeVisible()
  })

  test('switches active, archived and all filters', async ({ page }) => {
    await openStudents(page)

    await page.getByLabel('Status').selectOption('archived')
    await expect(page.getByText('Diya Patel')).toBeVisible()
    await expect(page.getByText('Aarav Sharma')).toHaveCount(0)

    await page.getByLabel('Status').selectOption('all')
    await expect(page.getByText('Aarav Sharma')).toBeVisible()
    await expect(page.getByText('Diya Patel')).toBeVisible()

    await page.getByLabel('Status').selectOption('active')
    await expect(page.getByText('Aarav Sharma')).toBeVisible()
    await expect(page.getByText('Diya Patel')).toHaveCount(0)
  })

  test('creates a student with validation and keyboard-safe dialog behavior', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 })
    const state = await openStudents(page)

    await page.getByRole('button', { name: 'Add student' }).click()
    await expect(page.getByRole('heading', { name: 'Add student' })).toBeVisible()
    await page.getByRole('button', { name: 'Save student' }).click()
    await expect(page.getByText('Display name is required.', { exact: true })).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(page.getByRole('heading', { name: 'Add student' })).toHaveCount(0)

    await page.getByRole('button', { name: 'Add student' }).click()
    await page.getByLabel('Display name').fill('  Kavya Nair  ')
    await page.getByLabel('Phone').fill('+91 98765 43210')
    await page.getByLabel('Email').fill('kavya@example.test')
    await page.getByLabel('Guardian name').fill('  Ravi Nair  ')
    await page.getByLabel('Notes').fill('  New student note  ')
    await page.getByRole('button', { name: 'Save student' }).click()

    await expect(page.getByText('Student added')).toBeVisible()
    await expect(page.getByText('Kavya Nair')).toBeVisible()
    expect(state.studentMutations).toBe(1)
    expect(state.students[WORKSPACE_ID]?.some((item) => item.display_name === 'Kavya Nair')).toBe(
      true,
    )
    await page.screenshot({ path: `${EVIDENCE}/desktop-students-created.png`, fullPage: true })
  })

  test('edits a student and clears an optional field', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 })
    const state = await openStudents(page)

    await page.getByRole('button', { name: 'Edit Aarav Sharma' }).click()
    await expect(page.getByRole('heading', { name: 'Edit student' })).toBeVisible()
    await expect(page.getByLabel('Phone')).toHaveValue('+91 98765 43210')
    await page.getByLabel('Display name').fill('Aarav Sharma Updated')
    await page.getByLabel('Phone').fill('')
    await page.getByRole('button', { name: 'Save student' }).click()

    await expect(page.getByText('Student updated')).toBeVisible()
    await expect(page.getByText('Aarav Sharma Updated')).toBeVisible()
    const updated = state.students[WORKSPACE_ID]?.find((item) => item.id === STUDENT_ID)
    expect(updated?.contact_phone).toBeNull()
  })

  test('views details, archives with confirmation and restores', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 })
    await openStudents(page)

    await page.getByRole('button', { name: 'View details for Aarav Sharma' }).click()
    const details = page.getByRole('dialog', { name: 'Aarav Sharma' })
    await expect(details).toBeVisible()
    await expect(details.getByText('+91 98765 43210')).toBeVisible()
    await expect(details.getByText('aarav@example.test')).toBeVisible()

    await details.getByRole('button', { name: 'Archive' }).click()
    const confirmation = page.getByRole('dialog', { name: 'Archive student?' })
    await expect(confirmation).toBeVisible()
    await expect(confirmation.getByText(/preserved/i)).toBeVisible()
    await confirmation.getByRole('button', { name: 'Archive student' }).click()
    await expect(page.getByText('Student archived')).toBeVisible()
    await expect(page.getByText('No students yet')).toBeVisible()

    await page.getByLabel('Status').selectOption('archived')
    await expect(page.getByRole('button', { name: 'Aarav Sharma', exact: true })).toBeVisible()
    await page.getByRole('button', { name: 'Restore Aarav Sharma' }).click()
    await expect(page.getByText('Student restored')).toBeVisible()
    await expect(page.getByRole('button', { name: 'Aarav Sharma', exact: true })).toHaveCount(0)
  })

  test('viewer reads but cannot mutate', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 })
    await openStudents(page, {
      role: 'viewer',
      workspaces: [workspace('Demo Tutoring Workspace', WORKSPACE_ID, 'viewer')],
    })

    await expect(page.getByText('Aarav Sharma')).toBeVisible()
    await expect(page.getByRole('button', { name: 'Add student' })).toHaveCount(0)
    await expect(page.getByRole('button', { name: 'Edit Aarav Sharma' })).toHaveCount(0)
    await expect(page.getByRole('button', { name: 'Archive Aarav Sharma' })).toHaveCount(0)
    await expect(page.getByRole('button', { name: 'View details for Aarav Sharma' })).toBeVisible()
    await expect(page.getByText(/cannot create, edit, archive or restore/i)).toBeVisible()
  })

  test('workspace switching loads isolated records without stale rows', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 })
    await openStudents(page, {
      workspaces: [
        workspace('Workspace A', WORKSPACE_ID),
        workspace('Workspace B', SECOND_WORKSPACE_ID),
      ],
      students: {
        [WORKSPACE_ID]: [student(WORKSPACE_ID, STUDENT_ID, 'Workspace A Student')],
        [SECOND_WORKSPACE_ID]: [
          student(
            SECOND_WORKSPACE_ID,
            '66666666-6666-4666-8666-666666666666',
            'Workspace B Student',
          ),
        ],
      },
    })

    await expect(page.getByText('Workspace A Student')).toBeVisible()
    await page.locator('aside').getByLabel('Select workspace').selectOption(SECOND_WORKSPACE_ID)
    await expect(page.getByText('Workspace B Student')).toBeVisible()
    await expect(page.getByText('Workspace A Student')).toHaveCount(0)
  })

  test('shows a usable list error with retry', async ({ page }) => {
    await openStudents(page, { studentListFailures: 2 })

    await expect(page.getByText('Could not load students')).toBeVisible()
    await expect(page.getByText('Try again shortly.')).toBeVisible()
    await page.getByRole('button', { name: 'Try again' }).click()
    await expect(page.getByText('Aarav Sharma')).toBeVisible()
  })

  test('remains usable at 360, 390 and desktop widths', async ({ page }) => {
    await seedSession(page)
    await installApi(page)

    for (const width of [360, 390, 1280]) {
      await page.setViewportSize({ width, height: width < 1024 ? 844 : 900 })
      await page.goto('/students')
      await expect(page.getByRole('heading', { name: 'Students', exact: true })).toBeVisible()
      await expect(page.getByText('Aarav Sharma')).toBeVisible()
      await expectNoHorizontalOverflow(page)
    }

    await page.setViewportSize({ width: 390, height: 844 })
    await page.goto('/students')
    await expect(page.getByText('Aarav Sharma')).toBeVisible()
    await page.screenshot({ path: `${EVIDENCE}/mobile-students-390.png`, fullPage: true })
  })
})
