/** Records docs/media/volunteer-offline.gif:  MEDIA=1 playwright test -c playwright.offline.config.ts */
import { expect, test } from '@playwright/test'
import gifenc from 'gifenc'
import { writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { PNG } from 'pngjs'

const OUTPUT = fileURLToPath(new URL('../../../docs/media/volunteer-offline.gif', import.meta.url))

test.use({
  viewport: { width: 390, height: 760 },
  deviceScaleFactor: 1,
  permissions: ['geolocation'],
  geolocation: { latitude: 12.9756, longitude: 80.2207 },
})

test('record the offline demonstration', async ({ page, context }) => {
  test.skip(!process.env['MEDIA'], 'only when recording')
  const frames: { png: Buffer; ms: number }[] = []

  const shot = async (caption: string, ms = 2200) => {
    await page.evaluate((text) => {
      document.getElementById('caption')?.remove()
      const label = document.createElement('div')
      label.id = 'caption'
      label.textContent = text
      label.style.cssText =
        'position:fixed;left:12px;right:12px;bottom:70px;z-index:99;padding:10px 14px;' +
        'border-radius:12px;background:#0b1220;color:#fff;font:600 15px Inter,sans-serif;' +
        'text-align:center;pointer-events:none'
      document.body.appendChild(label)
    }, caption)
    frames.push({ png: await page.screenshot(), ms })
    await page.evaluate(() => document.getElementById('caption')?.remove())
  }

  const slide = async (label: string) => {
    const thumb = page.getByRole('button', { name: label })
    await thumb.scrollIntoViewIfNeeded()
    const from = (await thumb.boundingBox())!
    const track = (await thumb.locator('..').boundingBox())!
    const y = from.y + from.height / 2
    await page.mouse.move(from.x + from.width / 2, y)
    await page.mouse.down()
    await page.mouse.move(from.x + track.width * 0.55, y, { steps: 4 })
    await shot('Slide to update the status', 700)
    await page.mouse.move(track.x + track.width, y, { steps: 4 })
    await page.mouse.up()
  }

  await page.goto('/login')
  await page.getByRole('button', { name: 'Volunteer with a boat' }).click()
  await expect(page.getByTestId('sync-indicator')).toContainText('Synced')
  await page.waitForFunction(() => navigator.serviceWorker.controller !== null)
  await page.reload()
  await expect(page.locator('.maplibregl-marker button').first()).toBeVisible()
  await page.waitForTimeout(4000) // the map tiles
  await shot('Online: open tasks around the volunteer', 2800)

  await page.getByRole('region', { name: 'Tasks' }).locator('[data-status="open"]').first().click()
  await page.getByRole('button', { name: 'Claim this task' }).click()
  await expect(page.getByTestId('task-status')).toHaveText('Claimed')
  await shot('Claim a task while there is signal')

  await context.setOffline(true)
  await expect(page.getByRole('status').filter({ hasText: /You.re offline/ })).toBeVisible()
  await shot('The signal drops')
  await slide('Slide to mark En route')
  await slide('Slide to mark On site')
  await page.getByLabel('Note for the control room').fill('Two adults and a child, water at waist')
  await page.getByRole('button', { name: 'Save note' }).click()
  await expect(page.getByTestId('sync-indicator')).toContainText('3 waiting')
  await page.getByRole('region', { name: 'Note and photo' }).evaluate((el) => {
    el.parentElement!.scrollTop = 0
  })
  await shot('Three changes saved on the phone', 2800)

  await page.reload()
  await expect(page.getByTestId('task-status')).toHaveText('On site')
  await shot('Reloaded with no signal: nothing is lost', 2800)

  await context.setOffline(false)
  await expect(page.getByTestId('sync-indicator')).toContainText('Synced')
  await shot('Signal returns: everything is sent, once', 3500)

  const gif = gifenc.GIFEncoder()
  for (const { png, ms } of frames) {
    const { data, width, height } = PNG.sync.read(png)
    const palette = gifenc.quantize(data, 256)
    gif.writeFrame(gifenc.applyPalette(data, palette), width, height, { palette, delay: ms })
  }
  gif.finish()
  writeFileSync(OUTPUT, gif.bytes())
})
