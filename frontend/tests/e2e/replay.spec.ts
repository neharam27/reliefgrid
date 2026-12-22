/**
 * The flood replay, from the landing page. It clears and rebuilds demo data, so it runs after
 * the other specs rather than among them.
 */
import { expect, test } from '@playwright/test'
import { newVisitor, signInAsCoordinator } from './helpers'

test('the landing page starts a replay, which can be stopped', async ({ browser }) => {
  const { page, context } = await newVisitor(browser)
  await page.goto('/')
  await page.getByRole('link', { name: 'Watch the flood replay' }).click()

  await expect(page).toHaveURL(/\/coord/)
  const bar = page.getByTestId('replay-bar')
  await expect(bar).toHaveAttribute('data-state', 'running')
  // Messages are arriving through the real pipeline, and the clock is moving.
  await expect(bar).toContainText(/[1-9]\d* of 600 messages/, { timeout: 30_000 })
  await expect(bar).not.toHaveText(/^Flood replay00:00/)

  await bar.getByRole('button', { name: 'Stop' }).click()
  await expect(bar).toHaveAttribute('data-state', 'stopped', { timeout: 15_000 })
  await bar.getByRole('button', { name: 'Close the replay timeline' }).click()
  await expect(bar).toBeHidden()
  await context.close()
})

test('the command palette offers the replay', async ({ browser }) => {
  const { page, context } = await newVisitor(browser)
  await signInAsCoordinator(page)
  await page.keyboard.press('Control+k')
  await page.getByPlaceholder(/Type a command/).fill('flood replay')
  // "Start" or, if a night is already running, "Stop".
  await expect(page.getByRole('option', { name: /the flood replay demo$/ })).toBeVisible()
  await context.close()
})
