// Draws the app icons from public/favicon.svg. Run after changing it: node scripts/make-icons.mjs
import { chromium } from '@playwright/test'
import { readFileSync, writeFileSync } from 'node:fs'

const svg = readFileSync(new URL('../public/favicon.svg', import.meta.url), 'utf8')
const channel = process.env.PW_CHANNEL ?? (process.platform === 'win32' ? 'msedge' : undefined)
const browser = await chromium.launch({ channel })
const page = await browser.newPage()

async function draw(name, size, { maskable = false } = {}) {
  // A maskable icon may be cut to any shape, so it has no corners and keeps to the middle.
  const art = maskable ? svg.replace(' rx="7"', ' rx="0"') : svg
  const inner = maskable ? Math.round(size * 0.8) : size
  await page.setViewportSize({ width: size, height: size })
  await page.setContent(
    `<style>html,body{margin:0;width:100%;height:100%;display:grid;place-items:center;` +
      `background:${maskable ? '#070B14' : 'transparent'}}svg{width:${inner}px;height:${inner}px}</style>${art}`,
  )
  const png = await page.screenshot({ omitBackground: !maskable })
  writeFileSync(new URL(`../public/icons/${name}`, import.meta.url), png)
}

await draw('icon-192.png', 192)
await draw('icon-512.png', 512)
await draw('maskable-512.png', 512, { maskable: true })
await draw('apple-touch-icon.png', 180, { maskable: true })
await browser.close()
