import { expect, type Browser, type BrowserContext, type Page } from '@playwright/test'

export const stamp = () =>
  `E2E-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`

/** A new person with their own cookies, as a second browser would be. */
export async function newVisitor(
  browser: Browser,
): Promise<{ context: BrowserContext; page: Page }> {
  const context = await browser.newContext()
  // Never let a test ask a public tile server for anything.
  await context.route(/cartocdn\.com|openstreetmap\.org/, (route) => route.abort())
  return { context, page: await context.newPage() }
}

export async function signInAsCoordinator(page: Page): Promise<void> {
  await page.goto('/login')
  await page.getByRole('button', { name: 'Coordinator' }).click()
  await expect(page).toHaveURL(/\/coord/)
  await expect(page.getByText('Live', { exact: true })).toBeVisible()
}

/** Files a report through the public form, as a frightened person would. Returns the tracking id. */
export async function fileReport(page: Page, description: string): Promise<string> {
  await page.goto('/report')
  await page.getByLabel('Describe the situation').fill(description)
  await page.getByText('Rescue', { exact: true }).click()
  await page.getByLabel('How many people?').fill('3')
  await page.getByRole('button', { name: 'Continue' }).click()

  await page.getByLabel('Street or area').fill('Velachery')
  const map = page.locator('.maplibregl-canvas')
  await expect(map).toBeVisible()
  const box = await map.boundingBox()
  if (!box) throw new Error('the map has no size')
  await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2)
  await page.getByRole('button', { name: 'Continue' }).click()

  await page.getByLabel('Phone number').fill('+91 90000 01234')
  await page.getByRole('button', { name: 'Send my report' }).click()
  await expect(page.getByTestId('tracking-code')).toHaveText(/^RG-[A-Z0-9]+$/)
  await page.getByRole('link', { name: 'See my request' }).click()
  await expect(page).toHaveURL(/\/track\/[0-9a-f-]{36}/)
  return page.url().split('/track/')[1] ?? ''
}

interface MapRequest {
  id: string
  status: string
  urgency: string
}

/** The requests the map was given, before it groups them into clusters. */
export function requestsOnMap(page: Page): Promise<MapRequest[]> {
  return page.evaluate(() => {
    const source = window.__reliefgrid?.map.getSource('requests') as unknown as
      { serialize: () => { data: { features: { properties: MapRequest }[] } } } | undefined
    return source?.serialize().data.features.map((f) => f.properties) ?? []
  })
}
