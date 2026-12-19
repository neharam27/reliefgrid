/**
 * Everything a volunteer does is written here first and sent afterwards, so that nothing
 * depends on there being a signal at the moment they do it.
 *
 * Each change has an id made on the phone, so sending it twice is harmless. The server
 * judges it against the task as it is then; a refusal puts the phone's copy back.
 */
import { ApiError } from '@/lib/api/errors'
import type { HelpRequest, TaskUpdate, UpdateResult } from '@/lib/api/types'
import { db, readMeta, writeMeta, type OutboxItem } from '@/lib/db'
import type { Transport } from '@/lib/transport'
import { uuid } from '@/lib/uuid'

// Not from `domain`, which reads the page's language: the service worker has no page.
type Status = HelpRequest['status']

export const BATCH = 50
/** The server accepts this many ids of tasks the phone already has. */
const MAX_KNOWN = 200
const UNSENT = ['pending', 'sending'] as const

export interface Change {
  task: HelpRequest
  /** Leave out to add a note or photo without changing the status. */
  newStatus?: Status
  note?: string
  photo?: Blob
}

/** The task as it will be once these changes are applied. */
export function overlay(task: HelpRequest, items: OutboxItem[]): HelpRequest {
  return items.reduce<HelpRequest>(
    (current, item) =>
      item.note_only || item.new_status === current.status
        ? current
        : {
            ...current,
            status: item.new_status,
            claimed_by: item.new_status === 'open' ? null : current.claimed_by,
          },
    task,
  )
}

async function unsentFor(requestId: string): Promise<OutboxItem[]> {
  const items = await db.outbox.where('request_id').equals(requestId).sortBy('client_time')
  return items.filter((item) => item.state === 'pending' || item.state === 'sending')
}

export function enqueue({ task, newStatus, note, photo }: Change): Promise<OutboxItem> {
  return db.transaction('rw', db.outbox, db.tasks, async () => {
    // Two quick taps in one millisecond must still have an order.
    const last = await db.outbox.orderBy('client_time').last()
    const at = Math.max(Date.now(), last ? Date.parse(last.client_time) + 1 : 0)
    const item: OutboxItem = {
      id: uuid(),
      request_id: task.id,
      new_status: newStatus ?? task.status,
      note_only: newStatus === undefined,
      note: note?.trim() || undefined,
      photo_blob: photo,
      photo_id: photo ? uuid() : undefined,
      client_time: new Date(at).toISOString(),
      attempts: 0,
      state: 'pending',
      label: task.location_text || task.area || 'a task',
    }
    await db.outbox.add(item)
    const current = (await db.tasks.get(task.id)) ?? task
    await db.tasks.put(overlay(current, [item]))
    return item
  })
}

const wire = (item: OutboxItem): TaskUpdate => ({
  id: item.id,
  request_id: item.request_id,
  new_status: item.new_status,
  note_only: item.note_only ?? false,
  client_time: item.client_time,
  note: item.note ?? null,
  photo_id: item.photo_id ?? null,
})

/** The server will never accept this as it is, so sending it again cannot help. */
const hopeless = (error: unknown) =>
  error instanceof ApiError && [400, 413, 422].includes(error.status)

async function uploadPhotos(transport: Transport, batch: OutboxItem[]): Promise<void> {
  for (const item of batch) {
    if (!item.photo_id || !item.photo_blob) continue
    try {
      await transport.upload(item.photo_id, item.photo_blob)
    } catch (error) {
      if (!hopeless(error)) throw error
      item.photo_id = undefined // the status matters more than the picture
      await db.outbox.update(item.id, { photo_id: undefined, photo_blob: undefined })
    }
  }
}

async function settle(results: UpdateResult[]): Promise<void> {
  await db.transaction('rw', db.outbox, db.tasks, async () => {
    for (const result of results) {
      const refused = result.result === 'rejected' || result.original_result === 'rejected'
      await db.outbox.update(result.id, {
        state: refused ? 'rejected' : result.result,
        reason: refused ? (result.reason ?? 'The server did not accept this change.') : undefined,
        photo_blob: undefined,
      })
    }
    // The server's copy replaces ours, with whatever is still waiting applied on top.
    const latest = new Map(results.map((result) => [result.request_id, result.current]))
    for (const [requestId, current] of latest) {
      if (!current) await db.tasks.delete(requestId)
      else await db.tasks.put(overlay(current, await unsentFor(requestId)))
    }
  })
}

/** Sends what is waiting, oldest first. Throws if it has to be tried again later. */
export async function sendPending(transport: Transport): Promise<void> {
  for (;;) {
    const waiting = await db.outbox.where('state').anyOf(UNSENT).sortBy('client_time')
    const batch = waiting.slice(0, BATCH)
    if (batch.length === 0) return
    const ids = batch.map((item) => item.id)
    await db.outbox
      .where('id')
      .anyOf(ids)
      .modify((item) => {
        item.state = 'sending'
        item.attempts += 1
      })
    try {
      await uploadPhotos(transport, batch)
      const results = await transport.send(batch.map(wire))
      await settle(results)
      if (!ids.every((id) => results.some((result) => result.id === id))) {
        throw new ApiError(502, 'incomplete', 'The server did not answer for every change.')
      }
    } catch (error) {
      if (hopeless(error)) {
        const reason = (error as ApiError).message
        await db.outbox.where('id').anyOf(ids).modify({ state: 'rejected', reason })
        await db.meta.delete('last_sync') // fetch everything again, to undo our guesses
        continue
      }
      await db.outbox
        .where('id')
        .anyOf(ids)
        .and((item) => item.state === 'sending')
        .modify({ state: 'pending' })
      throw error
    }
  }
}

/** Brings the phone's copy of the tasks up to date, keeping unsent changes on top. */
export async function pull(transport: Transport): Promise<void> {
  const known = await db.tasks.toCollection().primaryKeys()
  const whole = known.length > MAX_KNOWN
  const since = whole ? undefined : await readMeta('last_sync')
  const data = await transport.tasks(since, whole ? [] : known)
  await db.transaction('rw', db.tasks, db.outbox, db.meta, async () => {
    const sent = new Set(data.tasks.map((task) => task.id))
    const gone = whole ? known.filter((id) => !sent.has(id)) : data.removed
    for (const id of gone) {
      if ((await unsentFor(id)).length === 0) await db.tasks.delete(id)
    }
    for (const task of data.tasks) {
      await db.tasks.put(overlay(task, await unsentFor(task.id)))
    }
    await writeMeta('last_sync', data.server_time)
    await writeMeta('location_known', data.location_known)
  })
}

/** One thing at a time, across tabs and the service worker: sending and fetching both write. */
export async function exclusively<T>(work: () => Promise<T>): Promise<T> {
  if (typeof navigator !== 'undefined' && navigator.locks) {
    return await navigator.locks.request('rg-outbox', work)
  }
  return work()
}

/** 2 s doubling to 5 minutes, with jitter so that phones coming back do not all call at once. */
export function retryDelay(failures: number, random: () => number = Math.random): number {
  return Math.min(300_000, 2000 * 2 ** (failures - 1)) * (0.5 + random() / 2)
}

export type Outcome = 'done' | 'failed' | 'waiting'

export class SyncEngine {
  private failures = 0
  private notBefore = 0
  private running: Promise<Outcome> | null = null
  private again = false
  private timer: ReturnType<typeof setTimeout> | undefined

  constructor(
    private readonly transport: Transport,
    private readonly onBusy: (busy: boolean) => void = () => {},
  ) {}

  /** `force` ignores the backoff: the connection has just returned, or someone asked. */
  run({ force = false } = {}): Promise<Outcome> {
    if (force) this.notBefore = 0
    if (this.running) {
      this.again = true // something changed while we were busy
      return this.running
    }
    if (Date.now() < this.notBefore) return Promise.resolve('waiting')
    this.running = this.work().finally(() => {
      this.running = null
    })
    return this.running
  }

  stop(): void {
    clearTimeout(this.timer)
  }

  private async work(): Promise<Outcome> {
    clearTimeout(this.timer)
    this.onBusy(true)
    try {
      do {
        this.again = false
        await exclusively(async () => {
          await sendPending(this.transport)
          await pull(this.transport)
        })
      } while (this.again)
      this.failures = 0
      return 'done'
    } catch {
      this.failures += 1
      const delay = retryDelay(this.failures)
      this.notBefore = Date.now() + delay
      this.timer = setTimeout(() => void this.run(), delay + 50)
      return 'failed'
    } finally {
      this.onBusy(false)
    }
  }
}
