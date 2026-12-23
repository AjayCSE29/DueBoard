import { expect, test } from '@playwright/test'

import { installApi, seedSession, SECOND_WORKSPACE_ID, USER_ID, WORKSPACE_ID } from './helpers'

const EVIDENCE = '../docs/evidence/phase3'

test.describe('authentication and workspace flow', () => {
  test('sign-in screen and honest demo-unavailable state', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 })
    await page.goto('/overview')
    await expect(page).toHaveURL(/\/sign-in/)
    await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Synthetic demo entry' })).toBeVisible()
    await expect(page.getByText(/Synthetic demo entry is disabled in this build/i)).toBeVisible()
    await page.screenshot({ path: `${EVIDENCE}/mobile-sign-in-390.png`, fullPage: true })

    await page.getByLabel('Email').fill('not-an-email')
    await page.getByLabel('Password').fill('password')
    await page.getByRole('button', { name: 'Sign in' }).click()
    await expect(page.getByText('Enter a valid email address.')).toBeVisible()
  })

  test('workspace creation is real and selects the new workspace', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 })
    await seedSession(page)
    await installApi(page, { workspaces: [] })
    await page.goto('/overview')

    await expect(page.getByRole('heading', { name: 'Create your first workspace' })).toBeVisible()
    await page.getByLabel('Workspace name').fill('Kavita Maths Studio')
    await page.getByRole('button', { name: 'Create workspace' }).click()

    await expect(page.getByRole('heading', { name: 'Kavita Maths Studio' })).toBeVisible()
    await expect(page.getByText('Workspace created')).toBeVisible()
    await page.screenshot({ path: `${EVIDENCE}/desktop-workspace-created.png`, fullPage: true })
  })

  test('workspace selector switches workspaces', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 })
    await seedSession(page)
    await installApi(page, {
      workspaces: [
        {
          id: WORKSPACE_ID,
          name: 'Demo Tutoring Workspace',
          role: 'owner',
          timezone: 'Asia/Kolkata',
          currency: 'INR',
          is_demo: false,
          created_at: '2026-01-01T00:00:00+00:00',
        },
        {
          id: SECOND_WORKSPACE_ID,
          name: 'Weekend Science Batch',
          role: 'admin',
          timezone: 'Asia/Kolkata',
          currency: 'INR',
          is_demo: false,
          created_at: '2026-02-01T00:00:00+00:00',
        },
      ],
    })
    await page.goto('/overview')
    await expect(page.getByRole('heading', { name: 'Demo Tutoring Workspace' })).toBeVisible()

    const desktopSelector = page.locator('aside').getByLabel('Select workspace')
    await desktopSelector.selectOption(SECOND_WORKSPACE_ID)
    await expect(page.getByRole('heading', { name: 'Weekend Science Batch' })).toBeVisible()
    await expect(page.getByText('Admin', { exact: true }).first()).toBeVisible()
  })

  test('admin sees a read-only member list', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 })
    await seedSession(page)
    await installApi(page, { role: 'admin' })
    await page.goto('/settings')

    await expect(page.getByText(/Read-only member visibility/)).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Add an existing user' })).toHaveCount(0)
    await expect(page.getByRole('button', { name: 'Add member' })).toHaveCount(0)
    await expect(page.getByRole('button', { name: 'Update' })).toHaveCount(0)
    await page.screenshot({ path: `${EVIDENCE}/desktop-admin-settings.png`, fullPage: true })
  })

  test('tutor does not load or see the member list', async ({ page }) => {
    await seedSession(page)
    const state = await installApi(page, { role: 'tutor' })
    await page.goto('/settings')
    await expect(page.getByText('Member list restricted')).toBeVisible()
    expect(state.memberListRequests).toBe(0)
  })

  test('member identity is not inferred from the URL or session email', async ({ page }) => {
    await seedSession(page)
    await installApi(page, {
      role: 'owner',
      members: [
        {
          id: '33333333-3333-4333-8333-333333333333',
          user_id: USER_ID,
          role: 'owner',
          created_at: '2026-01-01T00:00:00+00:00',
        },
      ],
    })
    await page.goto('/settings?role=viewer')
    await expect(page.getByRole('heading', { name: 'Settings' })).toBeVisible()
    await expect(page.getByText('Owner access. You can manage membership.')).toBeVisible()
  })
})

test('unknown routes show the not-found screen', async ({ page }) => {
  await page.goto('/missing-page')
  await expect(page.getByRole('heading', { name: 'Page not found' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Return to overview' })).toBeVisible()
})

test('owner adds an existing user to the workspace', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 })
  await seedSession(page)
  const state = await installApi(page, { role: 'owner' })
  const newUserId = '99999999-9999-4999-8999-999999999999'
  await page.goto('/settings')

  await expect(page.getByRole('heading', { name: 'Add an existing user' })).toBeVisible()
  await page.getByLabel('Existing user UUID').fill(newUserId)
  await page.locator('#member-role').selectOption('tutor')
  await page.getByRole('button', { name: 'Add member' }).click()

  await expect(page.getByText('Member added')).toBeVisible()
  await expect(page.getByText(newUserId.slice(0, 8), { exact: true })).toBeVisible()
  expect(state.members.some((member) => member.user_id === newUserId)).toBe(true)
})
