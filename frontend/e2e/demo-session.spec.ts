import { randomInt } from 'node:crypto'

import { expect, test, type Page } from '@playwright/test'

const EVIDENCE = '../docs/evidence/phase3c'
const API_BASE_URL = 'http://127.0.0.1:8765'
const STORAGE_KEY = 'dueboard.demoToken'
async function configureDemoPage(page: Page): Promise<{ clientIp: string }> {
  const clientIp = `10.${randomInt(1, 255)}.${randomInt(1, 255)}.${randomInt(1, 255)}`
  await page.route('**/api/v1/demo/**', async (route) => {
    await route.continue({
      headers: {
        ...route.request().headers(),
        'x-forwarded-for': clientIp,
      },
    })
  })
  return { clientIp }
}

async function goToDemoSignIn(page: Page): Promise<void> {
  await page.goto('/sign-in')
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
  await expect(page.getByText(/Normal account sign-in is not configured/i)).toBeVisible()
}

async function enterDemo(page: Page): Promise<void> {
  await page.getByRole('button', { name: /Try synthetic demo/i }).click()
  await expect(page.getByRole('region', { name: 'Synthetic demo session' })).toBeVisible({
    timeout: 15_000,
  })
}

async function demoToken(page: Page): Promise<string> {
  return page.evaluate((key) => window.sessionStorage.getItem(key) ?? '', STORAGE_KEY)
}

async function revokeWithRequest(page: Page, token: string, clientIp: string): Promise<void> {
  const response = await page.request.delete(`${API_BASE_URL}/api/v1/demo/session`, {
    headers: {
      'X-Demo-Token': token,
      'X-Forwarded-For': clientIp,
    },
  })
  expect(response.status()).toBe(204)
}

async function expectNoHorizontalOverflow(page: Page): Promise<void> {
  const overflow = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    innerWidth: window.innerWidth,
  }))
  expect(overflow.scrollWidth).toBeLessThanOrEqual(overflow.innerWidth + 1)
}

test.describe('synthetic demo frontend', () => {
  test('entry, persistent banner, reset and exit use the real API', async ({ page }) => {
    const consoleMessages: string[] = []
    page.on('console', (message) => consoleMessages.push(message.text()))
    const { clientIp } = await configureDemoPage(page)
    await page.setViewportSize({ width: 1280, height: 900 })
    await goToDemoSignIn(page)
    await enterDemo(page)

    const banner = page.getByRole('region', { name: 'Synthetic demo session' })
    await expect(banner.getByText('Synthetic demo — not real data')).toBeVisible()
    await expect(banner.getByRole('button', { name: 'Reset demo' })).toBeVisible()
    await expect(banner.getByRole('button', { name: 'Exit demo' })).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Demo workspace' })).toBeVisible()
    await expect(page.getByText(/Business-data APIs are not implemented/i)).toBeVisible()
    await expect(page.getByText('₹')).toHaveCount(0)
    await page.screenshot({ path: `${EVIDENCE}/desktop-demo-overview.png`, fullPage: true })

    const beforeReset = await demoToken(page)
    expect(beforeReset).not.toBe('')
    expect(page.url()).not.toContain(beforeReset)
    expect(await page.evaluate(() => JSON.stringify(window.localStorage))).not.toContain(
      beforeReset,
    )
    expect(consoleMessages.join('\n')).not.toContain(beforeReset)
    await banner.getByRole('button', { name: 'Reset demo' }).click()
    await expect(page.getByText('Demo session reset')).toBeVisible()
    await expect.poll(async () => demoToken(page), { timeout: 15_000 }).not.toBe(beforeReset)

    await page
      .getByRole('navigation', { name: 'Primary' })
      .getByRole('link', { name: 'Students' })
      .click()
    await expect(page.getByRole('heading', { name: 'Students', exact: true })).toBeVisible()
    await expect(banner).toBeVisible()
    await expect(page.getByText('Student management is unavailable in demo mode')).toBeVisible()
    await page.screenshot({ path: `${EVIDENCE}/desktop-demo-students.png`, fullPage: true })

    await banner.getByRole('button', { name: 'Exit demo' }).click()
    await expect(page).toHaveURL(/\/sign-in/)
    await expect.poll(async () => demoToken(page)).toBe('')
    expect(clientIp).toMatch(/^10\./)
  })

  test('session restores on reload and the banner remains at mobile widths', async ({ page }) => {
    await configureDemoPage(page)
    await page.setViewportSize({ width: 390, height: 844 })
    await goToDemoSignIn(page)
    await enterDemo(page)
    const token = await demoToken(page)
    expect(token).not.toBe('')

    await page.reload()
    await expect(page.getByRole('region', { name: 'Synthetic demo session' })).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Demo workspace' })).toBeVisible()
    expect(await demoToken(page)).toBe(token)
    await expectNoHorizontalOverflow(page)
    await page.screenshot({ path: `${EVIDENCE}/mobile-demo-overview-390.png`, fullPage: true })

    await page.setViewportSize({ width: 360, height: 800 })
    await page.goto('/students')
    await expect(page.getByRole('region', { name: 'Synthetic demo session' })).toBeVisible()
    await expectNoHorizontalOverflow(page)
    await page.screenshot({ path: `${EVIDENCE}/mobile-demo-students-360.png`, fullPage: true })

    await page
      .getByRole('region', { name: 'Synthetic demo session' })
      .getByRole('button', { name: 'Exit demo' })
      .click()
    await expect(page).toHaveURL(/\/sign-in/)
  })

  test('transient verification outage retains the token and retries the same session', async ({
    page,
  }) => {
    const { clientIp } = await configureDemoPage(page)
    await page.setViewportSize({ width: 1280, height: 900 })
    await goToDemoSignIn(page)
    await enterDemo(page)
    const token = await demoToken(page)
    expect(token).not.toBe('')

    let issueRequests = 0
    page.on('request', (request) => {
      if (request.method() === 'POST' && request.url().endsWith('/api/v1/demo/sessions')) {
        issueRequests += 1
      }
    })

    let outage = true
    await page.route('**/api/v1/demo/session', async (route) => {
      if (outage && route.request().method() === 'GET') {
        await route.fulfill({
          status: 503,
          contentType: 'application/json',
          headers: {
            'access-control-allow-origin': 'http://127.0.0.1:4330',
            'access-control-allow-headers': 'x-demo-token,content-type',
          },
          body: JSON.stringify({
            error: { code: 'demo_unavailable', message: 'Temporarily unavailable.' },
          }),
        })
        return
      }
      await route.continue({
        headers: { ...route.request().headers(), 'x-forwarded-for': clientIp },
      })
    })

    await page.reload()
    await expect(page).toHaveURL(/\/sign-in/)
    await expect(page.getByText('Demo session verification unavailable')).toBeVisible()
    expect(await demoToken(page)).toBe(token)
    await page.screenshot({
      path: `${EVIDENCE}/desktop-demo-verification-unavailable.png`,
      fullPage: true,
    })

    for (let attempt = 0; attempt < 2; attempt += 1) {
      await page.getByRole('button', { name: 'Retry verification' }).click()
      await expect(page.getByText(/could not verify your stored demo session/i)).toBeVisible()
      expect(await demoToken(page)).toBe(token)
    }

    outage = false
    await page.getByRole('button', { name: 'Retry verification' }).click()
    await expect(page.getByRole('region', { name: 'Synthetic demo session' })).toBeVisible()
    expect(await demoToken(page)).toBe(token)
    expect(issueRequests).toBe(0)

    await page
      .getByRole('region', { name: 'Synthetic demo session' })
      .getByRole('button', { name: 'Exit demo' })
      .click()
    await expect(page).toHaveURL(/\/sign-in/)
  })

  test('an invalid or expired stored token is cleared honestly', async ({ page }) => {
    const { clientIp } = await configureDemoPage(page)
    await page.setViewportSize({ width: 390, height: 844 })
    await goToDemoSignIn(page)
    await enterDemo(page)
    const originalToken = await demoToken(page)
    await page.evaluate(({ key }) => window.sessionStorage.setItem(key, 'a'.repeat(64)), {
      key: STORAGE_KEY,
    })

    await page.reload()

    await expect(page).toHaveURL(/\/sign-in/)
    await expect(page.getByText(/expired or is no longer valid/i)).toBeVisible()
    expect(await demoToken(page)).toBe('')
    await page.screenshot({ path: `${EVIDENCE}/mobile-demo-expired-390.png`, fullPage: true })

    await revokeWithRequest(page, originalToken, clientIp)
  })

  test('demo mode never requests student business APIs', async ({ page }) => {
    const studentRequests: string[] = []
    page.on('request', (request) => {
      const path = new URL(request.url()).pathname
      if (path.startsWith('/api/v1/') && path.includes('/students')) {
        studentRequests.push(request.url())
      }
    })
    await configureDemoPage(page)
    await page.setViewportSize({ width: 1280, height: 900 })
    await goToDemoSignIn(page)
    await enterDemo(page)

    await page
      .getByRole('navigation', { name: 'Primary' })
      .getByRole('link', { name: 'Students' })
      .click()

    await expect(page.getByRole('heading', { name: 'Students', exact: true })).toBeVisible()
    await expect(page.getByText('Student management is unavailable in demo mode')).toBeVisible()
    expect(studentRequests).toHaveLength(0)

    await page
      .getByRole('region', { name: 'Synthetic demo session' })
      .getByRole('button', { name: 'Exit demo' })
      .click()
    await expect(page).toHaveURL(/\/sign-in/)
  })

  test('a revoked stored token clears local state on reload', async ({ page }) => {
    const { clientIp } = await configureDemoPage(page)
    await page.setViewportSize({ width: 1280, height: 900 })
    await goToDemoSignIn(page)
    await enterDemo(page)
    const token = await demoToken(page)
    expect(token).not.toBe('')

    await revokeWithRequest(page, token, clientIp)
    await page.reload()

    await expect(page).toHaveURL(/\/sign-in/)
    await expect(page.getByText(/expired or is no longer valid/i)).toBeVisible()
    expect(await demoToken(page)).toBe('')
  })
})
