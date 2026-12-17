import { defineConfig, devices } from '@playwright/test'

/**
 * These tests drive a running stack (`docker compose up -d --wait`, then the seed), because
 * the point is to prove the real parts work together. The API address is PLAYWRIGHT_API.
 *
 * The map style is a blank local one, so no test ever asks CARTO for a tile. MEDIA=1 turns
 * that off for the one spec that takes the README screenshot.
 */
const PORT = 5199
const media = Boolean(process.env['MEDIA'])
const api = process.env['PLAYWRIGHT_API'] ?? 'http://127.0.0.1:8010'
// Windows has Edge; elsewhere use the browser Playwright installs.
const channel = process.env['PW_CHANNEL'] ?? (process.platform === 'win32' ? 'msedge' : undefined)

export default defineConfig({
  testDir: 'tests/e2e',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [['list']],
  timeout: 60_000,
  expect: { timeout: 10_000 },
  use: { baseURL: `http://localhost:${PORT}`, trace: 'retain-on-failure', channel },
  projects: [
    {
      name: 'desktop',
      use: { ...devices['Desktop Chrome'], channel },
      testIgnore: /mobile|media|pwa/,
    },
    { name: 'mobile', use: { ...devices['Pixel 7'], channel }, testMatch: /mobile/ },
    {
      name: 'media',
      use: { ...devices['Desktop Chrome'], channel, viewport: { width: 1600, height: 900 } },
      testMatch: /media/,
    },
  ],
  webServer: {
    command: `pnpm exec vite --port ${PORT}`,
    url: `http://localhost:${PORT}`,
    reuseExistingServer: false,
    timeout: 60_000,
    env: {
      VITE_API_TARGET: api,
      VITE_E2E: '1',
      ...(media
        ? {}
        : { VITE_MAP_STYLE_DARK: '/blank-style.json', VITE_MAP_STYLE_LIGHT: '/blank-style.json' }),
    },
  },
})
