import { useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'
import { useCallback } from 'react'
import { create } from 'zustand'
import { api, ApiError, unwrap } from '@/lib/api/client'
import type { ReplayStatus } from '@/lib/api/types'
import i18n from '@/lib/i18n'
import { keys } from '../queries'
import { notify } from '../toast'

export const replayKey = ['replay'] as const

/** The demo's pace: six simulated hours in three minutes. */
export const REPLAY = { speed: 120, count: 600 } as const

interface ReplayUi {
  /** The run this screen has seen going, and so shows until dismissed. */
  watched: string | null
  /** The run the last live report was about. */
  reported: string | null
  watch: (run: string | null) => void
}

export const useReplayUi = create<ReplayUi>()((set) => ({
  watched: null,
  reported: null,
  watch: (watched) => set({ watched }),
}))

export function useReplay(enabled: boolean) {
  return useQuery({
    queryKey: replayKey,
    queryFn: () => unwrap(api.GET('/api/v1/demo/replay/status')),
    enabled,
    // In case the live feed is down.
    refetchInterval: (query) => (query.state.data?.state === 'running' ? 5000 : false),
  })
}

const STATS_EVERY_MS = 5000
let statsRead = 0

export function applyProgress(client: QueryClient, progress: ReplayStatus): void {
  if (useReplayUi.getState().reported !== progress.run_id) {
    // The first report of a night comes after the last one's requests were cleared away, so
    // what the screen holds is out of date.
    useReplayUi.setState({ reported: progress.run_id, watched: progress.run_id })
    void client.invalidateQueries()
    return
  }
  // The hourly figures are not pushed live, and a night goes by in minutes.
  if (Date.now() - statsRead > STATS_EVERY_MS) {
    statsRead = Date.now()
    void client.invalidateQueries({ queryKey: keys.stats })
  }
  // Reports leave out the curve, which does not change.
  client.setQueryData<ReplayStatus>(replayKey, (known) => known && { ...known, ...progress })
}

const explain = (error: Error) =>
  notify(
    error instanceof ApiError && error.slug === 'conflict'
      ? i18n.t('replay.cannotStart')
      : error.message,
    'error',
  )

export function useReplayControls() {
  const client = useQueryClient()
  const start = useMutation({
    mutationFn: () =>
      unwrap(api.POST('/api/v1/demo/replay/start', { body: { ...REPLAY, seed: null } })),
    onSuccess: (status) => {
      client.setQueryData(replayKey, status)
      useReplayUi.getState().watch(status.run_id ?? null)
      notify(i18n.t('replay.started'))
    },
    onError: explain,
  })
  const stop = useMutation({
    mutationFn: () => unwrap(api.POST('/api/v1/demo/replay/stop')),
    onError: explain,
  })
  // `mutate` stays the same function from one render to the next, so effects can depend on it.
  const { mutate: begin } = start
  const { mutate: halt } = stop
  return {
    start: useCallback(() => begin(), [begin]),
    stop: useCallback(() => halt(), [halt]),
    starting: start.isPending,
  }
}
