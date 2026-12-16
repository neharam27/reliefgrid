import { expect, test, type Page } from '@playwright/test'
import { idsOnMap, newRequestIds, newVisitor, signInAsCoordinator, stamp } from './helpers'

const API = process.env['PLAYWRIGHT_API'] ?? 'http://127.0.0.1:8010'

function linkCount(page: Page): Promise<number> {
  return page.evaluate(() => {
    const source = window.__reliefgrid?.map.getSource('duplicate-links') as unknown as
      { serialize: () => { data: { features: unknown[] } } } | undefined
    return source?.serialize().data.features.length ?? 0
  })
}

test('three reports of one incident are grouped, drawn linked on the map, and can be merged', async ({
  browser,
}) => {
  const coordinator = await newVisitor(browser)
  const reporter = await newVisitor(browser)
  const token = stamp()
  await signInAsCoordinator(coordinator.page)
  await coordinator.page.getByRole('tab', { name: /Review/ }).click()
  const linksBefore = await linkCount(coordinator.page)
  const known = await idsOnMap(coordinator.page)

  // A place of its own for this run, so an earlier run's cluster cannot absorb these.
  const lat = 13.1 + Math.random() * 0.05
  const lng = 80.2 + Math.random() * 0.05
  const tellings = [
    ['Boat needed by the bridge, elderly man stuck alone', 0, 0],
    ['Old man stuck alone at the bridge, please send a boat', 0.0008, 0.0009],
    ['Elderly person trapped alone near the bridge, need boat', -0.0007, -0.0008],
  ] as const
  for (const [text, dLat, dLng] of tellings) {
    const response = await reporter.page.request.post(`${API}/api/v1/intake/form`, {
      data: {
        phone: `+91 90000 0${String(Math.floor(1000 + Math.random() * 8999))}`,
        description: `${text} ${token}`,
        lat: lat + dLat,
        lng: lng + dLng,
        need_types: ['rescue'],
        vulnerable: ['elderly'],
      },
    })
    expect(response.status()).toBe(202)
  }

  // Two lines, one from the primary to each duplicate.
  await expect.poll(() => linkCount(coordinator.page), { timeout: 15_000 }).toBe(linksBefore + 2)

  const ids = await newRequestIds(coordinator.page, known, 3)
  const rows = coordinator.page.locator(
    ids.map((id) => `[data-testid="request-row"][data-request-id="${id}"]`).join(', '),
  )
  await expect(rows).toHaveCount(3)
  await expect(coordinator.page.getByText('Possible duplicate').first()).toBeVisible()

  await rows.nth(0).click()
  const panel = coordinator.page.getByTestId('cluster-panel')
  await expect(panel).toBeVisible()
  await expect(panel.getByTestId('cluster-member')).toHaveCount(3)
  await expect(panel.getByText(/% alike/).first()).toBeVisible()

  // The AI Explain panel quotes the message back.
  await expect(coordinator.page.getByTestId('explain-panel').locator('mark').first()).toBeVisible()

  await panel.getByRole('button', { name: /Merge all \(2\)/ }).click()
  await expect(coordinator.page.getByText('Merged 2 reports.')).toBeVisible()
  await expect(panel.getByText('Nothing left to merge.')).toBeVisible()

  await reporter.context.close()
  await coordinator.context.close()
})

test('the SMS simulator shows a message moving through the pipeline', async ({ browser }) => {
  const coordinator = await newVisitor(browser)
  await signInAsCoordinator(coordinator.page)
  await coordinator.page.getByRole('button', { name: /Simulate SMS/ }).click()
  const simulator = coordinator.page.getByTestId('sms-simulator')
  await simulator.getByLabel('A sample message').selectOption({ label: 'Tamil: trapped on a roof' })
  await simulator.getByRole('button', { name: 'Send' }).click()

  const steps = simulator.getByRole('list', { name: 'Pipeline steps' })
  await expect(steps.locator('[data-step="routed"][data-done="true"]')).toBeVisible({
    timeout: 15_000,
  })
  for (const step of ['received', 'extracted', 'geocoded', 'scored', 'deduped', 'routed']) {
    await expect(steps.locator(`[data-step="${step}"][data-done="true"]`)).toBeVisible()
  }
  await simulator.getByRole('button', { name: 'Open the request' }).click()
  await expect(coordinator.page.getByTestId('explain-panel')).toBeVisible()
  await expect(coordinator.page.getByTestId('explain-panel').locator('mark').first()).toBeVisible()
  await coordinator.context.close()
})
