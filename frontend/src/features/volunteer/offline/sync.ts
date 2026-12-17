/** Keeps the phone and the server in step for as long as a volunteer screen is open. */
import { useEffect, useState } from 'react'
import { create } from 'zustand'
import { liveUrl } from '@/features/coordinator/live'
import { refreshSession } from '@/features/auth/session'
import { useAuth } from '@/features/auth/store'
import { api, unwrap } from '@/lib/api/client'
import { claimDevice, writeMeta } from '@/lib/db'
import { SyncEngine } from '@/lib/outbox'
import { httpTransport } from '@/lib/transport'
import { LiveSocket, type ConnectionState } from '@/lib/ws'

const EVERY_MS = 30_000

interface SyncState {
  busy: boolean
  /** The last attempt did not get through. */
  failed: boolean
  connection: ConnectionState
}

export const useSyncState = create<SyncState>()(() => ({
  busy: false,
  failed: false,
  connection: 'connecting',
}))

export const transport = httpTransport(() => useAuth.getState().accessToken, refreshSession)

const engine = new SyncEngine(transport, (busy) => useSyncState.setState({ busy }))

/** Lets the browser send what is waiting even if this tab is closed first. */
async function askForBackgroundSync(): Promise<void> {
  const registration = await navigator.serviceWorker?.getRegistration()
  const sync = (registration as unknown as { sync?: { register(tag: string): Promise<void> } })
    ?.sync
  await sync?.register('rg-outbox')
}

export async function syncNow(options: { force?: boolean } = {}): Promise<void> {
  if (!navigator.onLine) {
    await askForBackgroundSync().catch(() => {})
    return
  }
  const outcome = await engine.run(options)
  if (outcome === 'waiting') return
  useSyncState.setState({ failed: outcome === 'failed' })
  if (outcome === 'failed') await askForBackgroundSync().catch(() => {})
}

/** What only the screens need. Kept on the phone for when there is no signal. */
async function refreshExtras(): Promise<void> {
  try {
    const [me, camps] = await Promise.all([
      unwrap(api.GET('/api/v1/volunteers/me')),
      unwrap(api.GET('/api/v1/camps')),
    ])
    await writeMeta('me', me)
    await writeMeta('camps', camps)
  } catch {
    // The copy from last time will do.
  }
}

/** Returns false until the phone's store belongs to this volunteer. */
export function useVolunteerSync(userId: string): boolean {
  const [ready, setReady] = useState(false)

  useEffect(() => {
    let stopped = false
    let soon: ReturnType<typeof setTimeout> | undefined
    // Many events can arrive together; one fetch answers them all.
    const shortly = () => {
      clearTimeout(soon)
      soon = setTimeout(() => void syncNow(), 300)
    }
    const everything = () => {
      void syncNow({ force: true })
      void refreshExtras()
    }
    const periodically = () => void syncNow()
    const onVisible = () => document.visibilityState === 'visible' && periodically()
    // The service worker was woken by Background Sync and leaves the sending to this page.
    const onWorker = (event: MessageEvent) => event.data?.type === 'rg-sync' && everything()

    const socket = new LiveSocket({
      url: () => liveUrl(useAuth.getState().accessToken),
      onState: (connection) => useSyncState.setState({ connection }),
      onConnected: shortly,
      onEvent: (event) => {
        if (event.type.startsWith('request.')) shortly()
        else if (event.type.startsWith('camp.')) void refreshExtras()
      },
      refresh: async () => Boolean(await refreshSession()),
    })
    const connect = async () => {
      if (!useAuth.getState().accessToken) await refreshSession()
      if (stopped) return
      socket.stop()
      socket.start()
    }
    const back = () => {
      everything()
      void connect()
    }

    let timer: ReturnType<typeof setInterval> | undefined
    // Nothing is sent or fetched until the store is known to be this volunteer's.
    void claimDevice(userId).then(() => {
      if (stopped) return
      setReady(true)
      void connect().then(everything)
      timer = setInterval(periodically, EVERY_MS)
      window.addEventListener('online', back)
      window.addEventListener('focus', periodically)
      navigator.serviceWorker?.addEventListener('message', onWorker)
      document.addEventListener('visibilitychange', onVisible)
    })
    return () => {
      stopped = true
      clearInterval(timer)
      clearTimeout(soon)
      window.removeEventListener('online', back)
      window.removeEventListener('focus', periodically)
      navigator.serviceWorker?.removeEventListener('message', onWorker)
      document.removeEventListener('visibilitychange', onVisible)
      socket.stop()
      engine.stop()
    }
  }, [userId])

  return ready
}
