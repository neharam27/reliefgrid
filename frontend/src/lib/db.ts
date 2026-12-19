/** What the volunteer's phone keeps: their tasks, and what they did that is not sent yet. */
import Dexie, { type Table } from 'dexie'
import type { Camp, HelpRequest, Me } from '@/lib/api/types'

// Not from `domain`, which reads the page's language: the service worker has no page.
type Status = HelpRequest['status']

export type OutboxState = 'pending' | 'sending' | 'applied' | 'duplicate' | 'rejected'

export interface OutboxItem {
  id: string
  request_id: string
  new_status: Status
  /** Says nothing about the status, so it cannot clash with a change made meanwhile. */
  note_only?: boolean
  note?: string
  photo_id?: string
  /** Kept until the server has the change. */
  photo_blob?: Blob
  client_time: string
  attempts: number
  state: OutboxState
  /** Why the server refused it. */
  reason?: string
  /** Where the task was, so a refusal still makes sense after the task is gone. */
  label: string
}

interface Meta {
  owner: string
  last_sync: string
  location_known: boolean
  me: Me
  camps: Camp[]
}

class ReliefDb extends Dexie {
  tasks!: Table<HelpRequest, string>
  outbox!: Table<OutboxItem, string>
  meta!: Table<{ key: string; value: unknown }, string>

  constructor() {
    super('reliefgrid')
    this.version(1).stores({
      tasks: 'id',
      outbox: 'id, state, request_id, client_time',
      meta: 'key',
    })
  }
}

export const db = new ReliefDb()

export async function readMeta<K extends keyof Meta>(key: K): Promise<Meta[K] | undefined> {
  return (await db.meta.get(key))?.value as Meta[K] | undefined
}

export async function writeMeta<K extends keyof Meta>(key: K, value: Meta[K]): Promise<void> {
  await db.meta.put({ key, value })
}

export async function wipe(): Promise<void> {
  await db.transaction('rw', db.tasks, db.outbox, db.meta, async () => {
    await Promise.all([db.tasks.clear(), db.outbox.clear(), db.meta.clear()])
  })
}

/** One person's tasks and unsent work must never be shown or sent as another's. */
export async function claimDevice(userId: string): Promise<void> {
  if ((await readMeta('owner')) !== userId) {
    await wipe()
    await writeMeta('owner', userId)
  }
}

export const countUnsent = () => db.outbox.where('state').anyOf('pending', 'sending').count()
