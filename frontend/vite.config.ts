/// <reference types="vitest/config" />
import { fileURLToPath } from 'node:url'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
import { VitePWA } from 'vite-plugin-pwa'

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
  plugins: [
    react(),
    tailwindcss(),
    VitePWA({
      strategies: 'injectManifest',
      srcDir: 'src',
      filename: 'sw.ts',
      injectRegister: false, // main.tsx registers it, in the built app only
      manifest: {
        name: 'ReliefGrid Volunteer',
        short_name: 'ReliefGrid',
        description: 'Flood-response tasks that keep working without a signal',
        start_url: '/volunteer',
        scope: '/',
        display: 'standalone',
        theme_color: '#0369a1',
        background_color: '#f7f9fc',
        icons: [
          { src: '/icons/icon-192.png', sizes: '192x192', type: 'image/png' },
          { src: '/icons/icon-512.png', sizes: '512x512', type: 'image/png' },
          {
            src: '/icons/maskable-512.png',
            sizes: '512x512',
            type: 'image/png',
            purpose: 'maskable',
          },
        ],
      },
      injectManifest: { globPatterns: ['**/*.{js,css,html,svg,png,json,woff2}'] },
    }),
  ],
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
