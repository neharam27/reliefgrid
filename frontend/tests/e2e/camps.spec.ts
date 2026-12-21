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

test('choosing a role changes nothing until it is saved and confirmed', async ({ browser }) => {
  const admin = await newVisitor(browser)
  await signInAs(admin.page, 'Admin', /\/admin/)
  const suffix = Math.floor(Math.random() * 9000 + 1000)
  const name = `E2E Helper ${suffix}`

  await admin.page.getByRole('button', { name: 'Add user' }).click()
  const dialog = admin.page.getByRole('dialog')
  await dialog.getByLabel('Name', { exact: true }).fill(name)
  await dialog.getByLabel('Phone', { exact: true }).fill(`+91 90000 0${suffix}`)
  await dialog.getByLabel('Starting password').fill(`e2e-password-${suffix}`)
  await dialog.getByLabel('Role').selectOption('volunteer')
  await dialog.getByRole('button', { name: 'Create account' }).click()
  await expect(dialog).toBeHidden()
  // Focus goes back to the button that opened the dialog, not to the top of the page.
  await expect(admin.page.getByRole('button', { name: 'Add user' })).toBeFocused()

  await admin.page.getByPlaceholder('Name, phone or email').fill(name)
  const row = admin.page.getByRole('row').filter({ hasText: name })
  const role = row.getByRole('combobox', { name: `Role of ${name}` })
  let writes = 0
  admin.page.on('request', (request) => {
    if (request.method() === 'PATCH') writes += 1
  })

  await role.focus()
  await admin.page.keyboard.press('ArrowDown')
  await expect(role).toHaveValue('admin')
  await row.getByRole('button', { name: 'Undo' }).click()
  await expect(role).toHaveValue('volunteer')
  expect(writes).toBe(0)

  await role.selectOption('coordinator')
  await row.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(dialog).toContainText('Volunteer → Coordinator')
  expect(writes).toBe(0)
  await dialog.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(dialog).toBeHidden()
  await expect(role).toHaveValue('coordinator')
  await expect(role).toBeFocused()
  await expect(row.getByRole('button', { name: 'Save', exact: true })).toBeHidden()
  expect(writes).toBe(1)
  await admin.context.close()
})

test('giving a camp a second manager warns first', async ({ browser }) => {
  const admin = await newVisitor(browser)
  await signInAs(admin.page, 'Admin', /\/admin/)
  const suffix = Math.floor(Math.random() * 9000 + 1000)

  await admin.page.getByRole('button', { name: 'Add user' }).click()
  const dialog = admin.page.getByRole('dialog')
  await dialog.getByLabel('Name', { exact: true }).fill(`E2E Second ${suffix}`)
  await dialog.getByLabel('Phone', { exact: true }).fill(`+91 90000 0${suffix}`)
  await dialog.getByLabel('Starting password').fill(`e2e-password-${suffix}`)
  await dialog.getByLabel('Role').selectOption('camp_manager')
  // The demo camp manager's camp: the one the other tests rely on, so it is not taken.
  await dialog.getByLabel('Camp', { exact: true }).selectOption({
    label: 'Velachery Corporation School',
  })
  await dialog.getByRole('button', { name: 'Create account' }).click()
  await expect(dialog.getByRole('alert')).toContainText('Demo Camp Manager manages this camp now')
  await expect(dialog.getByRole('button', { name: 'Replace and create' })).toBeVisible()
  await dialog.getByRole('button', { name: 'Cancel' }).click()
  await expect(dialog).toBeHidden()
  await admin.context.close()
})

test('a camp keeps supplies named in Tamil, and can take one off the list', async ({ browser }) => {
  const manager = await newVisitor(browser)
  await signInAs(manager.page, 'Camp manager', /\/camp/)
  const page = manager.page
  const item = `பாய் ${Date.now() % 100000}`
  const row = page.getByTestId(`stock-${item.replace(' ', '_')}`)

  await page.getByLabel('Item name').fill('<b>')
  await page.getByRole('button', { name: 'Add', exact: true }).click()
  await expect(page.getByRole('alert')).toContainText('starting with one of them')

  await page.getByLabel('Item name').fill(item)
  await page.getByRole('button', { name: 'Add', exact: true }).click()
  await page.getByRole('button', { name: 'Save 1 change' }).click()
  await expect(page.getByRole('button', { name: 'Nothing to save' })).toBeVisible()
  await page.reload()
  await expect(row).toBeVisible()

  await row.getByRole('button', { name: `Remove ${item}` }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Remove', exact: true }).click()
  await expect(row).toBeHidden()
  await page.reload()
  await expect(page.getByTestId('occupancy')).toBeVisible()
  await expect(row).toHaveCount(0)

  // Offline nothing can be saved, so nothing is offered, and it is said once.
  await manager.context.setOffline(true)
  await expect(page.getByRole('button', { name: 'Add one person' })).toBeDisabled()
  await expect(page.getByText(/You are offline/)).toHaveCount(1)
  await manager.context.setOffline(false)
  await expect(page.getByRole('button', { name: 'Add one person' })).toBeEnabled()
  await manager.context.close()
})
