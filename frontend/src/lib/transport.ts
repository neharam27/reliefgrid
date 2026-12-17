/** The three calls the outbox needs. Plain fetch, so the service worker can use it too. */
import { ApiError, problemError, unreachable } from '@/lib/api/errors'
import type { SyncTasks, TaskUpdate, UpdateResult } from '@/lib/api/types'

export interface Transport {
  tasks(since: string | undefined, known: string[]): Promise<SyncTasks>
  send(items: TaskUpdate[]): Promise<UpdateResult[]>
  upload(photoId: string, photo: Blob): Promise<void>
}

export function httpTransport(
  token: () => string | null,
  refresh: () => Promise<string | null>,
): Transport {
  async function call(path: string, init: RequestInit = {}): Promise<Response> {
    const attempt = async (bearer: string) => {
      const headers = new Headers(init.headers)
      headers.set('Authorization', `Bearer ${bearer}`)
      try {
        return await fetch(path, { ...init, headers })
      } catch {
        throw unreachable()
      }
    }
    const current = token() ?? (await refresh())
    if (!current) throw new ApiError(401, 'unauthorized', 'Sign in again to send your changes.')
    let response = await attempt(current)
    if (response.status === 401) {
      const fresh = await refresh()
      if (fresh) response = await attempt(fresh)
    }
    if (!response.ok) {
      throw problemError(response.status, await response.json().catch(() => null))
    }
    return response
  }

  return {
    async tasks(since, known) {
      const query = new URLSearchParams(known.map((id) => ['known', id]))
      if (since) query.set('since', since)
      return (await call(`/api/v1/sync/tasks?${query}`)).json()
    },
    async send(items) {
      const response = await call('/api/v1/sync/updates', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ items }),
      })
      return ((await response.json()) as { results: UpdateResult[] }).results
    },
    async upload(photoId, photo) {
      await call(`/api/v1/uploads/${photoId}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'image/jpeg' },
        body: photo,
      })
    },
  }
}
