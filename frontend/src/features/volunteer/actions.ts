import { signOut } from '@/features/auth/session'
import { api, unwrap } from '@/lib/api/client'
import type { HelpRequest } from '@/lib/api/types'
import { countUnsent, db, wipe, writeMeta } from '@/lib/db'
import { enqueue, exclusively, type Change } from '@/lib/outbox'
import { syncNow } from './offline/sync'

export const HELD = ['claimed', 'en_route', 'on_site']

export const vibrate = (ms = 50) => void navigator.vibrate?.(ms)

/** Saved on the phone at once; sent when it can be. */
export async function record(change: Change): Promise<void> {
  await enqueue(change)
  vibrate()
  void syncNow({ force: true })
}

/** Needs a connection: two volunteers must never both believe a task is theirs. */
export async function claim(task: HelpRequest): Promise<void> {
  try {
    await exclusively(async () => {
      const claimed = await unwrap(
        api.POST('/api/v1/requests/{request_id}/claim', {
          params: { path: { request_id: task.id } },
        }),
      )
      await db.tasks.put(claimed)
    })
    vibrate(120)
  } finally {
    void syncNow({ force: true })
  }
}

export async function setAvailability(isAvailable: boolean): Promise<void> {
  const me = await unwrap(
    api.POST('/api/v1/volunteers/me/location', { body: { is_available: isAvailable } }),
  )
  await writeMeta('me', me)
}

/** Takes this volunteer's data off the phone as well as ending the session. */
export async function leave(): Promise<void> {
  const unsent = await countUnsent()
  if (
    unsent > 0 &&
    !window.confirm(`${unsent} changes have not been sent and will be lost. Sign out anyway?`)
  ) {
    return
  }
  await signOut()
  // After any sync that is under way, so that it cannot put anything back.
  await exclusively(wipe)
}
