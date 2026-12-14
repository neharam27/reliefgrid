/// <reference types="vitest/config" />
import { fileURLToPath } from 'node:url'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// The browser only ever talks to this origin. Vite forwards /api (and the WebSocket),
// which keeps the refresh cookie same-site and needs no CORS.
const proxy = {
  '/api': {
    target: process.env.VITE_API_TARGET ?? 'http://127.0.0.1:8010',
    ws: true,
    xfwd: true, // so that rate limits see the real visitor, not this server
  },
}

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  server: { port: 5173, strictPort: true, proxy },
  preview: { port: 4173, strictPort: true, proxy },
  build: {
    rollupOptions: {
      output: { manualChunks: { maplibre: ['maplibre-gl'], charts: ['recharts'] } },
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./tests/setup.ts'],
    include: ['src/**/*.test.{ts,tsx}', 'tests/unit/**/*.test.{ts,tsx}'],
    css: false,
  },
})
