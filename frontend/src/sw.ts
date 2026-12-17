/**
 * The service worker: keeps the app opening with no signal, keeps the map that has been
 * seen, and sends waiting changes when the browser says the connection is back.
 */
/// <reference lib="webworker" />
import { clientsClaim } from 'workbox-core'
import { ExpirationPlugin } from 'workbox-expiration'
import {
  cleanupOutdatedCaches,
  createHandlerBoundToURL,
  precacheAndRoute,
} from 'workbox-precaching'
import { NavigationRoute, registerRoute } from 'workbox-routing'
import { CacheFirst, NetworkFirst } from 'workbox-strategies'
import { readMeta } from '@/lib/db'
import { exclusively, sendPending } from '@/lib/outbox'
import { httpTransport } from '@/lib/transport'

declare const self: ServiceWorkerGlobalScope & {
  __WB_MANIFEST: { url: string; revision: string | null }[]
}

const DAY = 86_400

precacheAndRoute(self.__WB_MANIFEST)
cleanupOutdatedCaches()
clientsClaim()

// Any page of the app opens from the cache; the router takes it from there.
registerRoute(
  new NavigationRoute(createHandlerBoundToURL('index.html'), {
    denylist: [/^\/api\//, /^\/docs/, /^\/openapi/],
  }),
)

registerRoute(
  ({ url }) => url.hostname.endsWith('cartocdn.com'),
  new CacheFirst({
    cacheName: 'rg-map',
    plugins: [
      new ExpirationPlugin({ maxEntries: 2000, maxAgeSeconds: 7 * DAY, purgeOnQuotaError: true }),
    ],
  }),
)

/**
 * Only the volunteer app's own reads. A coordinator must never be shown an old answer, the
 * session must not be cached, and the tasks are kept in the database instead.
 */
registerRoute(
  ({ url, request, sameOrigin }) =>
    sameOrigin &&
    url.pathname.startsWith('/api/v1/') &&
    !/^\/api\/v1\/(auth|sync)\//.test(url.pathname) &&
    request.referrer !== '' &&
    new URL(request.referrer).pathname.startsWith('/volunteer'),
  new NetworkFirst({
    cacheName: 'rg-api',
    networkTimeoutSeconds: 3,
    plugins: [new ExpirationPlugin({ maxEntries: 100, maxAgeSeconds: DAY })],
  }),
)

/** A new access token for the person whose changes are waiting, and nobody else. */
async function refresh(): Promise<string | null> {
  return await navigator.locks.request('rg-refresh', async () => {
    const response = await fetch('/api/v1/auth/refresh', {
      method: 'POST',
      credentials: 'same-origin',
    })
    if (!response.ok) return null
    const session = (await response.json()) as { access_token: string; user: { id: string } }
    return session.user.id === (await readMeta('owner')) ? session.access_token : null
  })
}

async function sendWaiting(): Promise<void> {
  const open = await self.clients.matchAll({ type: 'window' })
  const volunteer = open.filter((client) => new URL(client.url).pathname.startsWith('/volunteer'))
  // An open page sends them itself: only one place should be renewing the session.
  if (volunteer.length > 0) {
    volunteer.forEach((client) => client.postMessage({ type: 'rg-sync' }))
    return
  }
  if (open.length > 0) return
  let token: string | null = null
  const transport = httpTransport(
    () => token,
    async () => (token = await refresh()),
  )
  await exclusively(() => sendPending(transport)) // throwing makes the browser try again
}

// Background Sync, where the browser has it. Not in TypeScript's library.
self.addEventListener('sync', ((event: ExtendableEvent & { tag: string }) => {
  if (event.tag === 'rg-outbox') event.waitUntil(sendWaiting())
}) as EventListener)
