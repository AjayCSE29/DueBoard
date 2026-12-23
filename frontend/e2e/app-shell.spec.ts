import { expect, test, type Page } from '@playwright/test'

import { gotoAuthenticatedOverview, installApi, seedSession } from './helpers'

const EVIDENCE = '../docs/evidence/phase3'

async function expectNoHorizontalOverflow(page: Page, context = '') {
  const overflow = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    innerWidth: window.innerWidth,
  }))
  expect(overflow.scrollWidth, context).toBeLessThanOrEqual(overflow.innerWidth + 1)
}

test.describe('authenticated application shell', () => {
  test('desktop navigation, overview and product route', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 })
    await gotoAuthenticatedOverview(page)

    const desktopNav = page.getByRole('navigation', { name: 'Primary' })
    await expect(desktopNav.getByRole('link')).toHaveCount(7)
    await expect(desktopNav.getByRole('link', { name: 'Overview' })).toHaveAttribute(
      'aria-current',
      'page',
    )
    await expect(page.getByText('Financial overview is not connected')).toBeVisible()
    await expect(page.getByText('₹')).toHaveCount(0)
    await expectNoHorizontalOverflow(page)
    await page.screenshot({ path: `${EVIDENCE}/desktop-overview.png`, fullPage: true })

    await desktopNav.getByRole('link', { name: 'Students' }).click()
    await expect(page.getByRole('heading', { name: 'Students', exact: true })).toBeVisible()
    await expect(page.getByText('Aarav Sharma')).toBeVisible()
    await expect(page.getByRole('button', { name: 'Add student' })).toBeVisible()
    await expectNoHorizontalOverflow(page)
    await page.screenshot({ path: `${EVIDENCE}/desktop-students.png`, fullPage: true })
  })

  test('mobile navigation and More menu', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 })
    await gotoAuthenticatedOverview(page)

    const mobileNav = page.getByRole('navigation', { name: 'Primary mobile' })
    await expect(mobileNav).toBeVisible()
    await expect(mobileNav.getByRole('link')).toHaveCount(3)
    await expect(page.getByRole('button', { name: 'More' })).toBeVisible()
    await expectNoHorizontalOverflow(page)
    await page.screenshot({ path: `${EVIDENCE}/mobile-overview-390.png`, fullPage: true })

    await page.getByRole('button', { name: 'More' }).click()
    const moreDialog = page.getByRole('dialog', { name: 'More' })
    await expect(moreDialog).toBeVisible()
    for (const label of ['Fee Ledger', 'Reminders', 'Reports', 'Settings']) {
      await expect(moreDialog.getByRole('link', { name: label })).toBeVisible()
    }
    await page.screenshot({ path: `${EVIDENCE}/mobile-more-390.png` })

    await page.keyboard.press('Escape')
    await expect(moreDialog).toBeHidden()
  })

  test('all routes remain within 360, 390 and desktop viewports', async ({ page }) => {
    await seedSession(page)
    await installApi(page, { role: 'owner' })
    const routes = [
      '/overview',
      '/students',
      '/fee-ledger',
      '/reconciliation',
      '/reminders',
      '/reports',
      '/settings',
    ]

    for (const width of [360, 390, 1280]) {
      await page.setViewportSize({ width, height: width < 1024 ? 844 : 900 })
      for (const path of routes) {
        await page.goto(path)
        await page.locator('main h1').first().waitFor()
        await expectNoHorizontalOverflow(page, `${path} @ ${width}px`)
        if (width < 1024) {
          await expect(page.getByRole('navigation', { name: 'Primary mobile' })).toBeVisible()
        }
      }
    }
    await page.setViewportSize({ width: 360, height: 800 })
    await page.goto('/settings')
    await page.locator('main h1').first().waitFor()
    await page.screenshot({ path: `${EVIDENCE}/mobile-settings-360.png`, fullPage: true })
  })

  test('owner can use keyboard focus and mobile More dialog', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 })
    await gotoAuthenticatedOverview(page)
    await page.keyboard.press('Tab')
    const skipLink = page.getByRole('link', { name: 'Skip to main content' })
    await expect(skipLink).toBeFocused()

    const moreButton = page.getByRole('button', { name: 'More' })
    await moreButton.focus()
    await page.keyboard.press('Enter')
    await expect(page.getByRole('dialog', { name: 'More' })).toBeVisible()
  })
})
