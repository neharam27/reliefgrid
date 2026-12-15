import { expect, test } from '@playwright/test'
import { fileReport, newVisitor, stamp } from './helpers'

test('the report form works on a phone', async ({ browser }) => {
  const { page, context } = await newVisitor(browser)
  await fileReport(page, `Stuck on the first floor ${stamp()}`)
  await expect(page.getByTestId('track')).toBeVisible()
  // Nothing may need sideways scrolling on a small screen.
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  )
  expect(overflow).toBeLessThanOrEqual(0)
  await context.close()
})
