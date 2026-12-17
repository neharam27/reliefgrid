// @vitest-environment node
// The engine needs no page, and in jsdom a Blob cannot be copied into the database.
import 'fake-indexeddb/auto'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '@/lib/api/errors'
import type { HelpRequest, SyncTasks, TaskUpdate, UpdateResult } from '@/lib/api/types'
import { claimDevice, db, readMeta, wipe, writeMeta } from '@/lib/db'
import { BATCH, enqueue, pull, retryDelay, sendPending, SyncEngine } from '@/lib/outbox'
import type { Transport } from '@/lib/transport'
import { makeRequest as request } from '../factories'

const ME = 'volunteer-1'
const mine = (over: Partial<HelpRequest> = {}) =>
  request({ status: 'claimed', claimed_by: ME, location_text: 'Main Road', ...over })

const applied = (item: TaskUpdate, current: HelpRequest | null): UpdateResult => ({
  id: item.id,
  request_id: item.request_id,
  result: 'applied',
  original_result: null,
  reason: null,
  current,
})

/** A server that keeps one copy of each task and judges changes like the real one. */
function fakeServer(...tasks: HelpRequest[]) {
  const stored = new Map(tasks.map((task) => [task.id, task]))
  const seen = new Set<string>()
  const batches: TaskUpdate[][] = []
  const uploads: string[] = []
  const transport: Transport = {
    async tasks(_since, known): Promise<SyncTasks> {
      const visible = [...stored.values()].filter((t) => t.claimed_by === ME || t.status === 'open')
      return {
        server_time: new Date().toISOString(),
        tasks: visible,
        removed: known.filter((id) => !visible.some((t) => t.id === id)),
        location_known: true,
      }
    },
    async send(items) {
      batches.push(items)
      return items.map((item): UpdateResult => {
        const task = stored.get(item.request_id)!
        if (seen.has(item.id)) {
          return { ...applied(item, task), result: 'duplicate', original_result: 'applied' }
        }
        seen.add(item.id)
        if (task.claimed_by !== ME) {
          return {
            ...applied(item, task),
            result: 'rejected',
            reason: 'This task was reassigned to Kavya.',
          }
        }
        const changed = { ...task, status: item.new_status }
        stored.set(task.id, changed)
        return applied(item, changed)
      })
    },
    async upload(id) {
      uploads.push(id)
    },
  }
  return { transport, stored, batches, uploads }
}

const states = async () =>
  (await db.outbox.orderBy('client_time').toArray()).map((item) => item.state)

beforeEach(async () => {
  await wipe()
})
afterEach(() => vi.useRealTimers())

describe('doing something', () => {
  it('writes it down and updates the task before anything is sent', async () => {
    const task = mine()
    await db.tasks.put(task)

    await enqueue({ task, newStatus: 'en_route' })

    expect((await db.tasks.get(task.id))?.status).toBe('en_route')
    expect(await states()).toEqual(['pending'])
  })

  it('keeps the order of taps made in the same millisecond', async () => {
    vi.useFakeTimers({ now: new Date('2026-12-01T10:00:00Z'), toFake: ['Date'] })
    const task = mine()
    await db.tasks.put(task)

    await enqueue({ task, newStatus: 'en_route' })
    await enqueue({ task, newStatus: 'on_site' })

    const times = (await db.outbox.orderBy('client_time').toArray()).map((i) => i.new_status)
    expect(times).toEqual(['en_route', 'on_site'])
  })

  it('does not let a note move the status back', async () => {
    const task = mine()
    const server = fakeServer({ ...task, status: 'en_route' })
    await db.tasks.put(task)
    await enqueue({ task, note: 'gate is locked' })

    await pull(server.transport)
    expect((await db.tasks.get(task.id))?.status).toBe('en_route')
    await sendPending(server.transport)

    expect(server.batches[0]?.[0]?.note_only).toBe(true)
  })

  it('keeps unsent changes on top of what the server says', async () => {
    const task = mine()
    const server = fakeServer(task)
    await db.tasks.put(task)
    await enqueue({ task, newStatus: 'en_route' })

    await pull(server.transport)

    expect((await db.tasks.get(task.id))?.status).toBe('en_route')
  })
})

describe('sending', () => {
  it('sends once, oldest first, and marks each as applied', async () => {
    const task = mine()
    const server = fakeServer(task)
    await db.tasks.put(task)
    await enqueue({ task, newStatus: 'en_route' })
    await enqueue({ task, newStatus: 'on_site', note: '  three people  ' })

    await sendPending(server.transport)
    await sendPending(server.transport)

    expect(server.batches).toHaveLength(1)
    expect(server.batches[0]?.map((i) => i.new_status)).toEqual(['en_route', 'on_site'])
    expect(server.batches[0]?.[1]?.note).toBe('three people')
    expect(await states()).toEqual(['applied', 'applied'])
    expect(server.stored.get(task.id)?.status).toBe('on_site')
  })

  it('sends fifty at a time', async () => {
    const task = mine()
    const server = fakeServer(task)
    await db.tasks.put(task)
    for (let i = 0; i < BATCH + 3; i++) await enqueue({ task, note: `${i}` })

    await sendPending(server.transport)

    expect(server.batches.map((b) => b.length)).toEqual([BATCH, 3])
  })

  it('loses nothing and repeats nothing when the answer never arrives', async () => {
    const task = mine()
    const server = fakeServer(task)
    await db.tasks.put(task)
    await enqueue({ task, newStatus: 'en_route' })
    const send = server.transport.send
    server.transport.send = async (items) => {
      await send(items) // the server got it
      throw new ApiError(0, 'network', 'the signal dropped')
    }

    await expect(sendPending(server.transport)).rejects.toThrow('signal dropped')
    expect(await states()).toEqual(['pending'])

    server.transport.send = send
    await sendPending(server.transport)

    expect(await states()).toEqual(['duplicate'])
    expect(server.batches[1]?.[0]?.id).toBe(server.batches[0]?.[0]?.id)
    expect((await db.tasks.get(task.id))?.status).toBe('en_route')
  })

  it('picks up what was being sent when the app was closed', async () => {
    const task = mine()
    const server = fakeServer(task)
    await db.tasks.put(task)
    const item = await enqueue({ task, newStatus: 'en_route' })
    await db.outbox.update(item.id, { state: 'sending' })

    await sendPending(server.transport)

    expect(await states()).toEqual(['applied'])
  })

  it('puts the task back and says why when the server refuses', async () => {
    const task = mine()
    const server = fakeServer({ ...task, claimed_by: 'volunteer-2' })
    await db.tasks.put(task)
    await enqueue({ task, newStatus: 'en_route' })

    await sendPending(server.transport)

    const [item] = await db.outbox.toArray()
    expect(item?.state).toBe('rejected')
    expect(item?.reason).toContain('reassigned to Kavya')
    expect(await db.tasks.get(task.id)).toMatchObject({
      status: 'claimed',
      claimed_by: 'volunteer-2',
    })
  })

  it('does not let one unacceptable batch block the queue for ever', async () => {
    const task = mine()
    const server = fakeServer(task)
    await db.tasks.put(task)
    await enqueue({ task, newStatus: 'en_route' })
    await writeMeta('last_sync', '2026-12-01T00:00:00Z')
    server.transport.send = async () => {
      throw new ApiError(422, 'validation-error', 'One or more fields are invalid.')
    }

    await sendPending(server.transport)

    expect(await states()).toEqual(['rejected'])
    expect(await readMeta('last_sync')).toBeUndefined()
  })

  it('uploads a photo before the change that mentions it, then forgets the picture', async () => {
    const task = mine()
    const server = fakeServer(task)
    await db.tasks.put(task)
    await enqueue({ task, photo: new Blob(['jpeg'], { type: 'image/jpeg' }) })

    await sendPending(server.transport)

    const [item] = await db.outbox.toArray()
    expect(server.uploads).toEqual([item?.photo_id])
    expect(server.batches[0]?.[0]?.photo_id).toBe(item?.photo_id)
    expect(item?.photo_blob).toBeUndefined()
  })

  it('sends the status even if the photo is refused', async () => {
    const task = mine()
    const server = fakeServer(task)
    await db.tasks.put(task)
    await enqueue({ task, newStatus: 'en_route', photo: new Blob(['x']) })
    server.transport.upload = async () => {
      throw new ApiError(413, 'payload-too-large', 'The photo is too large.')
    }

    await sendPending(server.transport)

    expect(server.batches[0]?.[0]?.photo_id).toBeNull()
    expect(await states()).toEqual(['applied'])
  })
})

describe('fetching', () => {
  it('drops tasks that are no longer visible, unless something is waiting for them', async () => {
    const [taken, waiting] = [request({ claimed_by: 'x', status: 'claimed' }), mine()]
    const server = fakeServer(taken)
    await db.tasks.bulkPut([taken, waiting])
    await enqueue({ task: waiting, newStatus: 'en_route' })

    await pull(server.transport)

    expect(await db.tasks.get(taken.id)).toBeUndefined()
    expect(await db.tasks.get(waiting.id)).toBeDefined()
  })

  it('empties the phone when a different person signs in', async () => {
    await claimDevice(ME)
    await db.tasks.put(mine())
    await enqueue({ task: mine(), newStatus: 'en_route' })

    await claimDevice(ME)
    expect(await db.outbox.count()).toBe(1)
    await claimDevice('somebody-else')

    expect(await db.outbox.count()).toBe(0)
    expect(await db.tasks.count()).toBe(0)
  })
})

describe('trying again', () => {
  it('waits twice as long each time, up to five minutes', () => {
    const delays = [1, 2, 3, 20].map((n) => retryDelay(n, () => 1))
    expect(delays).toEqual([2000, 4000, 8000, 300_000])
  })

  it('holds off after a failure, unless the connection has just come back', async () => {
    const server = fakeServer()
    const tasks = vi.spyOn(server.transport, 'tasks')
    tasks.mockRejectedValueOnce(new ApiError(503, 'unavailable', 'busy'))
    const engine = new SyncEngine(server.transport)

    expect(await engine.run()).toBe('failed')
    expect(await engine.run()).toBe('waiting')
    expect(await engine.run({ force: true })).toBe('done')
    expect(tasks).toHaveBeenCalledTimes(2)
    engine.stop()
  })
})
