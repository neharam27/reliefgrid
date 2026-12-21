/** The volunteer app with no signal: built, served with its service worker, on a phone. */
import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import { fileURLToPath } from 'node:url'
import { stamp } from './helpers'

const PHOTO = fileURLToPath(new URL('../../public/icons/icon-192.png', import.meta.url))

interface Detail {
  status: string
  claimed_by_name: string | null
  field_updates: {
    new_status: string
    note: string | null
    photo_url: string | null
    result: string
  }[]
}

/** The control room, looking through the API. It keeps its connection when the phone loses it. */
async function coordinator(request: APIRequestContext) {
  const config = await (await request.get('/api/v1/public/config')).json()
  const session = await request.post('/api/v1/auth/login', {
    data: { login: 'coord@demo', password: config.demo_password },
  })
  const headers = { Authorization: `Bearer ${(await session.json()).access_token}` }
  const get = async <T>(path: string): Promise<T> =>
    (await request.get(`/api/v1${path}`, { headers })).json()
  return {
    headers,
    get,
    detail: (id: string) => get<Detail>(`/requests/${id}`),
  }
}

async function signIn(page: Page, account: string): Promise<void> {
  await page.goto('/login')
  await page.getByRole('button', { name: account }).click()
  await expect(page).toHaveURL(/\/volunteer/)
  await expect(page.getByTestId('sync-indicator')).toContainText('Synced')
  // From here on a reload is served by the service worker.
  await page.waitForFunction(() => navigator.serviceWorker.controller !== null)
}

/** Takes the most pressing open task and returns its id. */
async function claimOne(page: Page): Promise<string> {
  await page.getByRole('region', { name: 'Tasks' }).locator('[data-status="open"]').first().click()
  await page.getByRole('button', { name: 'Claim this task' }).click()
  await expect(page.getByTestId('task-status')).toHaveText('Claimed')
  return page.url().split('/tasks/')[1] ?? ''
}

async function slide(page: Page, label: string): Promise<void> {
  const thumb = page.getByRole('button', { name: label })
  await thumb.scrollIntoViewIfNeeded()
  const from = await thumb.boundingBox()
  const track = await thumb.locator('..').boundingBox()
  if (!from || !track) throw new Error('the slider has no size')
  const y = from.y + from.height / 2
  await page.mouse.move(from.x + from.width / 2, y)
  await page.mouse.down()
  await page.mouse.move(track.x + track.width, y, { steps: 8 })
  await page.mouse.up()
}

test('work done without a signal survives a reload and arrives exactly once', async ({
  page,
  context,
  request,
}) => {
  const control = await coordinator(request)
  await signIn(page, 'Volunteer with a boat')
  const id = await claimOne(page)
  const note = `Reached them, water at the door ${stamp()}`
  const banner = page.getByRole('status').filter({ hasText: /You.re offline/ })
  const status = page.getByTestId('task-status')

  await context.setOffline(true)
  await slide(page, 'Slide to mark En route')
  await expect(status).toHaveText('En route')
  await slide(page, 'Slide to mark On site')
  await expect(status).toHaveText('On site')
  await page.getByLabel('Note for the control room').fill(note)
  await page.locator('input[type="file"]').setInputFiles(PHOTO)
  await expect(page.getByText(/^\d+ KB$/)).toBeVisible()
  await page.getByRole('button', { name: 'Save note' }).click()
  await expect(banner).toContainText('3 changes waiting to sync')
  expect((await control.detail(id)).status).toBe('claimed') // nothing has left the phone

  await page.reload()

  await expect(banner).toContainText('3 changes waiting to sync')
  await expect(status).toHaveText('On site')
  await expect(page.getByTestId('my-update')).toHaveCount(3)

  await context.setOffline(false)

  await expect(page.getByTestId('sync-indicator')).toContainText('Synced')
  await expect(page.getByTestId('my-update').filter({ hasText: 'Synced' })).toHaveCount(3)
  const after = await control.detail(id)
  expect(after.status).toBe('on_site')
  expect(after.field_updates.map((u) => [u.new_status, u.note, u.result])).toEqual([
    ['en_route', null, 'applied'],
    ['on_site', null, 'applied'],
    ['on_site', note, 'applied'],
  ])
  const photo = after.field_updates[2]?.photo_url ?? ''
  const stored = await request.get(photo, { headers: control.headers })
  expect(stored.headers()['content-type']).toBe('image/jpeg')
})

test('a task reassigned while the volunteer was offline is reported, not overwritten', async ({
  page,
  context,
  request,
}) => {
  const control = await coordinator(request)
  await signIn(page, 'Volunteer on foot')
  const id = await claimOne(page)

  await context.setOffline(true)
  await slide(page, 'Slide to mark En route')
  await expect(page.getByTestId('task-status')).toHaveText('En route')

  const volunteers = await control.get<{ id: string; name: string }[]>('/volunteers/active')
  const other = volunteers.find((v) => !v.name.includes('on foot'))
  if (!other) throw new Error('there is no other available volunteer')
  const assigned = await request.post(`/api/v1/requests/${id}/assign`, {
    headers: control.headers,
    data: { volunteer_id: other.id },
  })
  expect(assigned.ok()).toBe(true)

  await context.setOffline(false)

  await expect(
    page.getByRole('alert').filter({ hasText: `reassigned to ${other.name}` }),
  ).toBeVisible()
  await expect(page.getByRole('button', { name: /^Slide to mark/ })).toHaveCount(0)
  await page.getByRole('link', { name: 'My tasks' }).click()
  await expect(page.getByTestId(`task-${id}`)).toHaveCount(0)
  const after = await control.detail(id)
  expect(after.status).toBe('claimed')
  expect(after.claimed_by_name).toBe(other.name)
  expect(after.field_updates.map((u) => u.result)).toEqual(['rejected'])
})

test('Chrome can install the app', async ({ page, context }) => {
  await signIn(page, 'Volunteer with a van')
  const devtools = await context.newCDPSession(page)

  const { installabilityErrors } = await devtools.send('Page.getInstallabilityErrors')
  const manifest = await devtools.send('Page.getAppManifest')

  // Every test browser is private; that one reason says nothing about the app.
  expect(installabilityErrors.map((e) => e.errorId).filter((e) => e !== 'in-incognito')).toEqual([])
  expect(manifest.errors).toEqual([])
  expect(JSON.parse(manifest.data ?? '{}')).toMatchObject({
    start_url: '/volunteer',
    display: 'standalone',
  })
})
