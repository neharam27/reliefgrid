import { test } from '@playwright/test'
import { newVisitor, signInAsCoordinator } from './helpers'

/** Takes the README screenshots against the real basemap: `MEDIA=1 pnpm e2e --project=media`. */
test.skip(!process.env['MEDIA'], 'only when MEDIA=1')

for (const theme of ['command', 'field'] as const) {
  test(`dashboard screenshot, ${theme} theme`, async ({ browser }) => {
    const { page, context } = await newVisitor(browser)
    await context.unroute(/cartocdn\.com|openstreetmap\.org/)
    await signInAsCoordinator(page)
    await page.evaluate((t) => localStorage.setItem('rg.theme.coord', t), theme)
    await page.reload()
    await page.waitForTimeout(6000) // tiles and markers settle
    const name = theme === 'command' ? 'coord-dashboard' : 'coord-dashboard-light'
    await page.screenshot({ path: `../docs/media/${name}.png` })
    await context.close()
  })
}
