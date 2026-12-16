import { expect, test } from '@playwright/test'
import { newVisitor, requestsOnMap, signInAsCoordinator, stamp } from './helpers'

const API = process.env['PLAYWRIGHT_API'] ?? 'http://127.0.0.1:8010'

/** The headline claim: a report shows up on a coordinator's screen within two seconds. */
test('a new report appears on the coordinator dashboard within two seconds', async ({
  browser,
}) => {
  const coordinator = await newVisitor(browser)
  const reporter = await newVisitor(browser)
  const token = stamp()
  await signInAsCoordinator(coordinator.page)
  await coordinator.page.getByRole('tab', { name: /Review/ }).click()
  const tickerBefore = await coordinator.page.getByTestId('ticker-item').count()
  const markersBefore = (await requestsOnMap(coordinator.page)).length

  // Time from the moment the report is sent to the moment it can be read on the other screen.
  // The words are rewritten into the AI's summary, so the signal is a new line on the ticker.
  const arrived = coordinator.page.waitForFunction(
    (before) => document.querySelectorAll('[data-testid="ticker-item"]').length > before,
    tickerBefore,
    { polling: 'raf', timeout: 10_000 },
  )
  const sentAt = Date.now()
  const response = await reporter.page.request.post(`${API}/api/v1/intake/form`, {
    data: {
      phone: '+91 90000 05678',
      description: `Knee-deep water, elderly parent alone ${token}`,
      lat: 12.9815,
      lng: 80.218,
      need_types: ['rescue'],
      vulnerable: ['elderly'],
    },
  })
  expect(response.status()).toBe(202)
  await arrived
  const elapsed = Date.now() - sentAt
  console.log(`report visible on the dashboard after ${elapsed} ms`)
  expect(elapsed).toBeLessThan(2000)

  await expect(coordinator.page.getByTestId('ticker-item')).toHaveCount(tickerBefore + 1)
  await expect(coordinator.page.getByTestId('ticker-item').first()).toContainText('New')
  expect((await requestsOnMap(coordinator.page)).length).toBe(markersBefore + 1)

  await reporter.context.close()
  await coordinator.context.close()
})
