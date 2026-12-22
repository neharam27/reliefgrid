import { devices, expect, test } from '@playwright/test'
import { idsOnMap, newRequestIds, newVisitor, signInAsCoordinator } from './helpers'

const API = process.env['PLAYWRIGHT_API'] ?? 'http://127.0.0.1:8010'

/** Takes the README screenshots against the real basemap: `MEDIA=1 pnpm e2e --project=media`. */
test.skip(!process.env['MEDIA'], 'only when MEDIA=1')

for (const theme of ['command', 'field'] as const) {
  test(`dashboard screenshot, ${theme} theme`, async ({ browser }) => {
    const { page, context } = await newVisitor(browser)
    await context.unroute(/cartocdn\.com|openstreetmap\.org/)
    await signInAsCoordinator(page)
    await page.evaluate((t) => localStorage.setItem('rg.theme.coord', t), theme)
    await page.reload()
    await page.waitForTimeout(5000) // tiles and markers settle
    // A little live activity, so the ticker has something to show.
    for (const description of [
      'Water entering ground floor, two children and grandmother, need help to leave',
      'Insulin needed urgently, road to the clinic is flooded',
    ]) {
      await context.request.post(`${API}/api/v1/intake/form`, {
        data: {
          phone: '+91 90000 07070',
          description,
          lat: 13.0,
          lng: 80.24,
          need_types: ['medical'],
        },
      })
    }
    await page.waitForTimeout(2500)
    const name = theme === 'command' ? 'coord-dashboard' : 'coord-dashboard-light'
    await page.screenshot({ path: `../docs/media/${name}.png` })
    await context.close()
  })
}

test('AI explain screenshot', async ({ browser }) => {
  const { page, context } = await newVisitor(browser)
  await context.unroute(/cartocdn\.com|openstreetmap\.org/)
  await signInAsCoordinator(page)
  const known = await idsOnMap(page)
  // Only words and a phone number: the AI finds the place, the needs and the people.
  await context.request.post(`${API}/api/v1/intake/form`, {
    data: {
      phone: '+91 90000 04321',
      description: 'Velachery 3rd st water chest level, paati 2nd floor, no food since morning',
    },
  })
  const [id] = await newRequestIds(page, known)
  await page.getByRole('tab', { name: /Review/ }).click()
  await page.locator(`[data-testid="request-row"][data-request-id="${id}"]`).click()
  await expect(page.getByTestId('explain-panel').locator('mark').first()).toBeVisible()
  await page.waitForTimeout(3500) // tiles settle
  await page.screenshot({ path: '../docs/media/ai-explain.png' })
  await context.close()
})

test('public status screenshot', async ({ browser }) => {
  const { page, context } = await newVisitor(browser)
  await context.unroute(/cartocdn\.com|openstreetmap\.org/)
  await page.goto('/status')
  await expect(page.getByRole('heading', { name: /Flood status/ })).toBeVisible()
  await page.waitForTimeout(4000) // tiles settle
  await page.screenshot({ path: '../docs/media/status.png' })
  await context.close()
})

test('camp manager screenshot', async ({ browser }) => {
  const { page, context } = await newVisitor(browser)
  await page.setViewportSize({ width: 430, height: 900 })
  await page.goto('/login')
  await page.getByRole('button', { name: 'Camp manager' }).click()
  await expect(page).toHaveURL(/\/camp/)
  await page.waitForTimeout(1500)
  await page.screenshot({ path: '../docs/media/camp-manager.png' })
  await context.close()
})

test('volunteer screenshot', async ({ browser }) => {
  const context = await browser.newContext({ ...devices['Pixel 7'] })
  const page = await context.newPage()
  await page.goto('/login')
  await page.getByRole('button', { name: 'Volunteer with a boat' }).click()
  await expect(page).toHaveURL(/\/volunteer/)
  await page.waitForTimeout(4000) // tiles settle
  await page.screenshot({ path: '../docs/media/volunteer.png' })
  await context.close()
})
