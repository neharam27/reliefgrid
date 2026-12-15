import { test } from '@playwright/test'
import { newVisitor, signInAsCoordinator } from './helpers'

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
