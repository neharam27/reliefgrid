import { expect, test, type Page } from '@playwright/test'
import { newVisitor, signInAsCoordinator } from './helpers'

async function signInAs(page: Page, button: string, home: RegExp): Promise<void> {
  await page.goto('/login')
  await page.getByRole('button', { name: button }).click()
  await expect(page).toHaveURL(home)
}

/** The phase's headline: a camp manager's count reaches a coordinator's screen by itself. */
test('a camp update in one browser shows on the coordinator dashboard live', async ({
  browser,
}) => {
  const manager = await newVisitor(browser)
  const coordinator = await newVisitor(browser)
  await signInAs(manager.page, 'Camp manager', /\/camp/)
  await signInAsCoordinator(coordinator.page)

  const name = (await manager.page.locator('#camp-name').textContent())?.trim() ?? ''
  expect(name).not.toBe('')
  const start = Number(await manager.page.getByTestId('occupancy').textContent())

  await coordinator.page.getByRole('tab', { name: 'Camps' }).click()
  const row = coordinator.page.getByTestId('camp-list').getByRole('button', { name })
  await expect(row).toContainText(`${start} /`)

  // Three presses in a run are one change on the server, and one event on the other screen.
  const add = manager.page.getByRole('button', { name: 'Add one person' })
  for (let i = 0; i < 3; i++) await add.click()
  await expect(manager.page.getByTestId('occupancy')).toHaveText(String(start + 3))
  await expect(row).toContainText(`${start + 3} /`, { timeout: 5_000 })

  // Put it back, so that the next run starts where this one did.
  const remove = manager.page.getByRole('button', { name: 'Remove one person' })
  for (let i = 0; i < 3; i++) await remove.click()
  await expect(row).toContainText(`${start} /`, { timeout: 5_000 })
  await manager.context.close()
  await coordinator.context.close()
})

test('a camp manager cannot open the coordinator screen or the admin screen', async ({
  browser,
}) => {
  const manager = await newVisitor(browser)
  await signInAs(manager.page, 'Camp manager', /\/camp/)
  await manager.page.goto('/admin')
  await expect(manager.page.getByText('This page is not for your account')).toBeVisible()
  await manager.page.goto('/coord')
  await expect(manager.page.getByText('This page is not for your account')).toBeVisible()
  await manager.context.close()
})

test('an admin adds a coordinator who can then sign in', async ({ browser }) => {
  const admin = await newVisitor(browser)
  await signInAs(admin.page, 'Admin', /\/admin/)
  const suffix = Math.floor(Math.random() * 9000 + 1000)
  const phone = `+91 90000 0${suffix}`
  const name = `E2E Coordinator ${suffix}`
  const password = `e2e-password-${suffix}`

  await admin.page.getByRole('button', { name: 'Add user' }).click()
  const dialog = admin.page.getByRole('dialog')
  await dialog.getByLabel('Name', { exact: true }).fill(name)
  await dialog.getByLabel('Phone', { exact: true }).fill(phone)
  await dialog.getByLabel('Starting password').fill(password)
  await dialog.getByLabel('Role').selectOption('coordinator')
  await dialog.getByRole('button', { name: 'Create account' }).click()
  await expect(dialog).toBeHidden()

  await admin.page.getByPlaceholder('Name, phone or email').fill(name)
  await expect(admin.page.getByText(name)).toBeVisible()

  const newcomer = await newVisitor(browser)
  await newcomer.page.goto('/login')
  await newcomer.page.getByLabel('Phone number or email').fill(phone)
  await newcomer.page.getByLabel('Password', { exact: true }).fill(password)
  await newcomer.page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await expect(newcomer.page).toHaveURL(/\/coord/)
  await admin.context.close()
  await newcomer.context.close()
})

test('the public status page shows the counts and no personal detail, in Tamil on request', async ({
  page,
}) => {
  await page.route(/cartocdn\.com|openstreetmap\.org/, (route) => route.abort())
  const response = page.waitForResponse('**/api/v1/public/status')
  await page.goto('/status')
  const body = JSON.stringify(await (await response).json())
  expect(body).not.toMatch(/\+91|@|phone|contact|description|summary/i)
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()

  await page.getByRole('button', { name: 'தமிழ்' }).click()
  await expect(page.locator('html')).toHaveAttribute('lang', 'ta')
  // The heading is now in Tamil letters, and stays so after a reload.
  await expect(page.getByRole('heading', { level: 1 })).toContainText(/[\u0B80-\u0BFF]/)
  await page.reload()
  await expect(page.locator('html')).toHaveAttribute('lang', 'ta')
})
