/**
 * Records the README's hero GIF and the Grafana screenshot while a flood replay runs:
 *   MEDIA=1 pnpm e2e --project=media record-demo
 * against a running stack with its demo data loaded. GRAFANA_URL if not on port 3001.
 *
 * The GIF is built from screenshots: one every couple of seconds of the three-minute replay.
 * It records a production build (see playwright.config.ts), which redraws far faster than dev.
 * The repository's size hook allows 1000 KB, and a raw recording is about 1.3 MB: keep about
 * two frames in three and show each a little longer before committing it.
 */
import { expect, test, type Browser, type Page } from '@playwright/test'
import gifenc from 'gifenc'
import { writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { PNG } from 'pngjs'
import { newVisitor, signInAsCoordinator } from './helpers'

const media = (name: string) =>
  fileURLToPath(new URL(`../../../docs/media/${name}`, import.meta.url))
const GRAFANA = process.env['GRAFANA_URL'] ?? 'http://127.0.0.1:3001'

const VIEW = { width: 1280, height: 760 }
const GIF_WIDTH = 1024
const EVERY_MS = 1800
const PLAY_MS = 200 // per frame, so the three-minute night plays in about ten seconds
const SOUTH = { lng: 80.205, lat: 12.955, zoom: 12.4 } // Velachery and Pallikaranai

test.skip(!process.env['MEDIA'], 'only when MEDIA=1')

interface Frame {
  pixels: Uint8Array
  ms: number
}

/** Averages each block of source pixels, so that small text survives being made smaller. */
function shrink(png: Buffer, width: number): { data: Uint8Array; height: number } {
  const source = PNG.sync.read(png)
  const scale = source.width / width
  const height = Math.round(source.height / scale)
  const data = new Uint8Array(width * height * 4)
  for (let y = 0; y < height; y += 1) {
    for (let x = 0; x < width; x += 1) {
      const sum = [0, 0, 0]
      let weight = 0
      for (let sy = y * scale; sy < (y + 1) * scale; sy = Math.floor(sy) + 1) {
        const tall = Math.min(Math.floor(sy) + 1, (y + 1) * scale) - sy
        for (let sx = x * scale; sx < (x + 1) * scale; sx = Math.floor(sx) + 1) {
          const area = tall * (Math.min(Math.floor(sx) + 1, (x + 1) * scale) - sx)
          const at =
            (Math.min(source.height - 1, Math.floor(sy)) * source.width +
              Math.min(source.width - 1, Math.floor(sx))) *
            4
          for (let c = 0; c < 3; c += 1) sum[c]! += source.data[at + c]! * area
          weight += area
        }
      }
      const to = (y * width + x) * 4
      for (let c = 0; c < 3; c += 1) data[to + c] = Math.round(sum[c]! / weight)
      data[to + 3] = 255
    }
  }
  return { data, height }
}

/** One palette for the whole film, and only the pixels that changed in each frame. */
function encode(frames: Frame[], width: number, height: number): Uint8Array {
  const sample = frames.filter((_, i) => i % 8 === 0 || i === frames.length - 1)
  const pooled = new Uint8Array(sample.reduce((n, f) => n + f.pixels.length, 0))
  sample.reduce((at, f) => {
    pooled.set(f.pixels, at)
    return at + f.pixels.length
  }, 0)
  const colours = gifenc.quantize(pooled, 255)
  const unchanged = colours.length
  const palette = [...colours, [0, 0, 0]]

  const gif = gifenc.GIFEncoder()
  let before: Uint8Array | null = null
  for (const [i, { pixels, ms }] of frames.entries()) {
    const now = gifenc.applyPalette(pixels, colours)
    const shown = before ? now.map((index, p) => (index === before![p] ? unchanged : index)) : now
    gif.writeFrame(shown, width, height, {
      ...(i === 0 ? { palette } : {}),
      delay: ms,
      dispose: 1,
      ...(i === 0 ? {} : { transparent: true, transparentIndex: unchanged }),
    })
    before = now
  }
  gif.finish()
  return gif.bytes()
}

/** Where the camera is at each point of the night: the city, then the south, then the city. */
async function aim(page: Page, progress: number, city: typeof SOUTH): Promise<void> {
  const ease = (from: number, to: number) => {
    const t = Math.max(0, Math.min(1, (progress - from) / (to - from)))
    return t * t * (3 - 2 * t)
  }
  const near = ease(0.46, 0.6) - ease(0.8, 0.93)
  const mix = (a: number, b: number) => a + (b - a) * near
  await page.evaluate(
    ([lng, lat, zoom]) => {
      // No return value: jumpTo gives back the whole map, and sending that across is slow.
      window.__reliefgrid?.map.jumpTo({ center: [lng!, lat!], zoom: zoom! })
    },
    [mix(city.lng, SOUTH.lng), mix(city.lat, SOUTH.lat), mix(city.zoom, SOUTH.zoom)],
  )
}

/** Taken near the end of the night: the curve is drawn, and the coordinator is still connected. */
async function photographGrafana(browser: Browser): Promise<void> {
  const context = await browser.newContext({ viewport: { width: 1600, height: 1180 } })
  const page = await context.newPage()
  await page.goto(`${GRAFANA}/d/reliefgrid/reliefgrid?from=now-4m&to=now&kiosk`)
  await expect(page.getByText('Messages accepted, by channel')).toBeVisible()
  await page.waitForTimeout(6000) // the panels draw after their queries answer
  await page.screenshot({ path: media('grafana.png') })
  await context.close()
}

test('record the flood replay', async ({ browser }) => {
  test.setTimeout(8 * 60_000)
  const { page, context } = await newVisitor(browser)
  await context.unroute(/cartocdn\.com|openstreetmap\.org/)
  await page.setViewportSize(VIEW)
  await signInAsCoordinator(page)
  await page.waitForTimeout(5000) // the map tiles

  const frames: Frame[] = []
  let height = 0
  const shot = async (ms = PLAY_MS) => {
    const small = shrink(await page.screenshot(), GIF_WIDTH)
    height = small.height
    frames.push({ pixels: small.data, ms })
  }

  await page.keyboard.press('Control+k')
  await page.getByPlaceholder(/Type a command/).fill('flood replay')
  await shot(1400)
  await page.keyboard.press('Enter')

  const bar = page.getByTestId('replay-bar')
  await expect(bar).toHaveAttribute('data-state', 'running')
  await page.waitForTimeout(1500)
  const city = await page.evaluate(() => {
    const map = window.__reliefgrid!.map
    const { lng, lat } = map.getCenter()
    return { lng, lat, zoom: map.getZoom() }
  })

  let photographed = false
  while ((await bar.getAttribute('data-state')) === 'running') {
    const began = Date.now()
    const percent = await bar.getByRole('progressbar').getAttribute('aria-valuenow')
    if (Number(percent) >= 85 && !photographed) {
      photographed = true
      await photographGrafana(browser)
    }
    await aim(page, Number(percent) / 100, city)
    await page.waitForTimeout(350) // tiles for the new view
    await shot()
    await page.waitForTimeout(Math.max(0, EVERY_MS - (Date.now() - began)))
  }
  await expect(bar).toHaveAttribute('data-state', 'finished')
  await page.waitForTimeout(1500)
  await shot(3000)

  writeFileSync(media('hero.gif'), encode(frames, GIF_WIDTH, height))
  await context.close()
})
