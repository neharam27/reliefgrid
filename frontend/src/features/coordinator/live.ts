/** Turns live events into cache patches, so the screen updates without reloading. */
import { useQueryClient, type QueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import { refreshSession } from '@/features/auth/session'
import { useAuth } from '@/features/auth/store'
import i18n from '@/lib/i18n'
import type { Camp, Counters, HelpRequest, ReplayStatus, Stats, Volunteer } from '@/lib/api/types'
import { LiveSocket, type LiveEvent } from '@/lib/ws'
import { remember, upsert } from './board'
import { campAlerts, newlyLow } from './campAlerts'
import { supplyName } from '@/features/camps/supplies'
import { notify } from './toast'
import { keys } from './queries'
import { applyProgress } from './replay/queries'
import { useSimulator } from './simulator'
import { useDashboard } from './state'

interface Moved {
  id: string
  lat: number | null
  lng: number | null
  is_available: boolean
}

function moveVolunteer(client: QueryClient, moved: Moved): void {
  const known = client.getQueryData<Volunteer[]>(keys.volunteers)
  if (!known?.some((v) => v.id === moved.id)) {
    // Someone has just come on duty: fetch their name and skills.
    if (moved.is_available) void client.invalidateQueries({ queryKey: keys.volunteers })
    return
  }
  client.setQueryData<Volunteer[]>(keys.volunteers, (all) =>
    moved.is_available
      ? all?.map((v) =>
          v.id === moved.id && moved.lat !== null && moved.lng !== null
            ? { ...v, lat: moved.lat, lng: moved.lng }
            : v,
        )
      : all?.filter((v) => v.id !== moved.id),
  )
}

export function applyEvent(client: QueryClient, event: LiveEvent): void {
  if (event.type === 'stats.tick') {
    client.setQueryData<Stats>(
      keys.stats,
      (stats) => stats && { ...stats, counters: event.data as Counters },
    )
  } else if (event.type === 'replay.progress') {
    applyProgress(client, event.data as ReplayStatus)
  } else if (event.type === 'volunteer.moved') {
    moveVolunteer(client, event.data as Moved)
  } else if (event.type === 'pipeline.step') {
    useSimulator.getState().recordStep(event)
  } else if (event.type === 'camp.updated') {
    const camp = event.data as Camp
    const before = client.getQueryData<Camp[]>(keys.camps)?.find((c) => c.id === camp.id)
    client.setQueryData<Camp[]>(keys.camps, (camps) =>
      camps?.map((c) => (c.id === camp.id ? camp : c)),
    )
    if (before) {
      for (const alert of campAlerts(before, camp)) {
        notify(
          i18n.t(`camps.alert.${alert}`, {
            name: camp.name,
            items: newlyLow(before, camp).map(supplyName).join(', '),
          }),
          alert === 'closed' ? 'info' : 'error',
        )
      }
    }
  } else if (event.type === 'intake.failed') {
    void client.invalidateQueries({ queryKey: keys.stats })
  } else if (event.type.startsWith('request.')) {
    const request = event.data as HelpRequest
    const before = client.getQueryData<HelpRequest[]>(keys.board)?.find((r) => r.id === request.id)
    remember(request)
    client.setQueryData<HelpRequest[]>(keys.board, (board) => board && upsert(board, request))
    void client.invalidateQueries({ queryKey: keys.request(request.id) })
    if (before?.claimed_by !== request.claimed_by) {
      void client.invalidateQueries({ queryKey: keys.volunteers })
    }
    useSimulator.getState().recordRequest(event, request)
    useDashboard.getState().announce(request, before, event)
  }
}

export function liveUrl(token: string | null, location: Location = window.location): string | null {
  if (!token) return null
  const scheme = location.protocol === 'https:' ? 'wss' : 'ws'
  return `${scheme}://${location.host}/api/v1/ws?token=${encodeURIComponent(token)}`
}

export function useLiveFeed(): void {
  const client = useQueryClient()
  useEffect(() => {
    const socket = new LiveSocket({
      url: () => liveUrl(useAuth.getState().accessToken),
      onState: useDashboard.getState().setConnection,
      onConnected: () => void client.invalidateQueries(),
      onEvent: (event) => applyEvent(client, event),
      refresh: async () => Boolean(await refreshSession()),
    })
    socket.start()
    return () => socket.stop()
  }, [client])
}
