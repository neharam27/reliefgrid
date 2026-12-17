import { defineConfig, devices } from '@playwright/test'

/**
 * Offline behaviour needs the built app and its service worker, so these tests use
 * `vite preview`, not the development server. Like the others they need a running stack.
 */
const PORT = 5198
const api = process.env['PLAYWRIGHT_API'] ?? 'http://127.0.0.1:8010'
const channel = process.env['PW_CHANNEL'] ?? (process.platform === 'win32' ? 'msedge' : undefined)
// MEDIA=1 keeps the real map, for the recording in the README.
const media = Boolean(process.env['MEDIA'])

export default defineConfig({
  testDir: 'tests/e2e',
  testMatch: /pwa/,
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [['list']],
  timeout: 90_000,
  expect: { timeout: 15_000 },
  use: {
    ...devices['Pixel 7'],
    baseURL: `http://localhost:${PORT}`,
    trace: 'retain-on-failure',
    channel,
  },
  webServer: {
    command: `pnpm exec vite build && pnpm exec vite preview --port ${PORT}`,
    url: `http://localhost:${PORT}`,
    reuseExistingServer: false,
    timeout: 180_000,
    env: {
      VITE_API_TARGET: api,
      VITE_E2E: '1',
      ...(media
        ? {}
        : { VITE_MAP_STYLE_DARK: '/blank-style.json', VITE_MAP_STYLE_LIGHT: '/blank-style.json' }),
    },
  },
})
