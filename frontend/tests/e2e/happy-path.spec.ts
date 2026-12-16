import { expect, test } from '@playwright/test'
import {
  fileReport,
  idsOnMap,
  newRequestIds,
  newVisitor,
  requestsOnMap,
  signInAsCoordinator,
  stamp,
} from './helpers'

/** Report → review queue → coordinator approves → open on the map → the reporter sees it. */
test('a report reaches the map once a coordinator approves it', async ({ browser }) => {
  const reporter = await newVisitor(browser)
  const coordinator = await newVisitor(browser)
  const token = stamp()

  await signInAsCoordinator(coordinator.page)
  const known = await idsOnMap(coordinator.page)
  const trackingId = await fileReport(reporter.page, `Water rising fast ${token}`)

  // It arrives in the review queue without anyone reloading.
  await coordinator.page.getByRole('tab', { name: /Review/ }).click()
  const [requestId] = await newRequestIds(coordinator.page, known)
  const row = coordinator.page.locator(
    `[data-testid="request-row"][data-request-id="${requestId}"]`,
  )
  await expect(row).toBeVisible()

  const status = async () =>
    (await requestsOnMap(coordinator.page)).find((r) => r.id === requestId)?.status ?? null

  // Held for review, it is already on the coordinator's map as such.
  await expect.poll(status).toBe('needs_review')

  await coordinator.page
    .getByTestId('review-queue')
    .getByRole('listitem')
    .filter({ has: row })
    .getByRole('button', { name: /^Approve/ })
    .click()
  await expect(coordinator.page.getByText(/Approved: now open to volunteers/)).toBeVisible()
  await expect(row).toHaveCount(0)
  await expect.poll(status).toBe('open')

  // And the person who reported it can see that it is now looking for a volunteer.
  await reporter.page.reload()
  await expect(
    reporter.page
      .getByRole('list', { name: 'Progress' })
      .getByRole('listitem')
      .filter({ hasText: 'Looking for a volunteer' }),
  ).toHaveAttribute('aria-current', 'step')
  expect(trackingId).toHaveLength(36)

  await reporter.context.close()
  await coordinator.context.close()
})
