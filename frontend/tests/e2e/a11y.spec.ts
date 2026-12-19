import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Page } from '@playwright/test'
import { fileReport, newVisitor, signInAsCoordinator } from './helpers'

/**
 * Automated accessibility checks on every main screen. They catch what a machine can catch
 * (contrast, names, roles, landmarks); keyboard use and screen-reader wording still need a person.
 */
async function violations(page: Page) {
  const results = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
    // The map is a canvas; its contents are available as the request list beside it.
    .exclude('.maplibregl-canvas')
    .analyze()
  return results.violations
    .filter((v) => v.impact === 'serious' || v.impact === 'critical')
    .map((v) => ({
      id: v.id,
      impact: v.impact,
      help: v.help,
      nodes: v.nodes
        .slice(0, 4)
        .map(
          (n) =>
            n.target.join(' ') + ' :: ' + n.html.slice(-260) + ' :: ' + (n.failureSummary ?? ''),
        ),
    }))
}

async function signInAs(page: Page, button: string, home: RegExp): Promise<void> {
  await page.goto('/login')
  await page.getByRole('button', { name: button }).click()
  await expect(page).toHaveURL(home)
}

const checked = async (page: Page) => {
  // Fonts, lists and the first paint of the map settle before the page is judged.
  await page.waitForLoadState('networkidle')
  expect(await violations(page)).toEqual([])
}

test.describe('public pages', () => {
  test.beforeEach(async ({ page }) => {
    await page.route(/cartocdn\.com|openstreetmap\.org/, (route) => route.abort())
  })

  test('the landing page', async ({ page }) => {
    await page.goto('/')
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
    await checked(page)
  })

  test('the landing page in Tamil', async ({ page }) => {
    await page.goto('/')
    await page.getByRole('button', { name: 'தமிழ்' }).click()
    await checked(page)
  })

  test('the sign-in page', async ({ page }) => {
    await page.goto('/login')
    await checked(page)
  })

  test('the report form, each step', async ({ page }) => {
    await page.goto('/report')
    await checked(page)
    await page.getByLabel('Describe the situation').fill('Water in the house, two people upstairs')
    await page.getByText('Rescue', { exact: true }).click()
    await page.getByLabel('How many people?').fill('2')
    await page.getByRole('button', { name: 'Continue' }).click()
    await checked(page)
  })

  test('the public status page', async ({ page }) => {
    await page.goto('/status')
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
    await checked(page)
  })

  test('the tracking page', async ({ page }) => {
    await fileReport(page, 'Water rising, family on the first floor')
    await checked(page)
  })
})

test.describe('signed-in screens', () => {
  test('the coordinator dashboard, each panel', async ({ browser }) => {
    const { context, page } = await newVisitor(browser)
    await signInAsCoordinator(page)
    await checked(page)
    for (const tab of ['Review', 'Camps', 'Stats']) {
      await page.getByRole('tab', { name: new RegExp(tab) }).click()
      await checked(page)
    }
    await context.close()
  })

  test('the volunteer screens', async ({ browser }) => {
    const { context, page } = await newVisitor(browser)
    await signInAs(page, 'Volunteer on foot', /\/volunteer/)
    await checked(page)
    await page.getByRole('link', { name: 'My tasks' }).click()
    await checked(page)
    await context.close()
  })

  test('the camp manager screen', async ({ browser }) => {
    const { context, page } = await newVisitor(browser)
    await signInAs(page, 'Camp manager', /\/camp/)
    await expect(page.getByTestId('occupancy')).toBeVisible()
    await checked(page)
    await context.close()
  })

  test('the admin screens, each tab', async ({ browser }) => {
    const { context, page } = await newVisitor(browser)
    await signInAs(page, 'Admin', /\/admin/)
    await checked(page)
    for (const tab of ['Organisations', 'Failed messages', 'Audit log']) {
      await page.getByRole('tab', { name: tab }).click()
      await checked(page)
    }
    await context.close()
  })
})
