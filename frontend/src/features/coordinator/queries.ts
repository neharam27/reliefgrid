import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap } from '@/lib/api/client'
import type { HelpRequest, RequestPage, RequestPatch } from '@/lib/api/types'
import { ACTIVE_STATUSES, remember, since, upsert } from './board'

export const keys = {
  board: ['board'] as const,
  camps: ['camps'] as const,
  volunteers: ['volunteers'] as const,
  stats: ['stats'] as const,
  request: (id: string) => ['request', id] as const,
}

const PAGE = 200
const MAX_PAGES = 10

async function fetchAll(status: HelpRequest['status'][], pages: number): Promise<HelpRequest[]> {
  const rows: HelpRequest[] = []
  let cursor: string | null = null
  for (let page = 0; page < pages; page += 1) {
    const result: RequestPage = await unwrap(
      api.GET('/api/v1/requests', {
        params: { query: { status, limit: PAGE, ...(cursor ? { cursor } : {}) } },
      }),
    )
    rows.push(...result.items)
    cursor = result.next_cursor
    if (!cursor) break
  }
  return rows
}

/** Everything still active, plus the most recently reported of what is finished. */
export function useBoard() {
  return useQuery({
    queryKey: keys.board,
    queryFn: async () => {
      const started = performance.now()
      const [active, closed] = await Promise.all([
        fetchAll([...ACTIVE_STATUSES], MAX_PAGES),
        fetchAll(['resolved', 'rejected', 'merged'], 1),
      ])
      return since([...active, ...closed], started)
    },
    refetchInterval: 60_000, // a safety net in case an event was lost
  })
}

export const useCamps = () =>
  useQuery({
    queryKey: keys.camps,
    queryFn: () => unwrap(api.GET('/api/v1/camps')),
    refetchInterval: 60_000,
  })

export const useVolunteers = () =>
  useQuery({
    queryKey: keys.volunteers,
    queryFn: () => unwrap(api.GET('/api/v1/volunteers/active')),
    refetchInterval: 30_000,
  })

export const useStats = () =>
  useQuery({
    queryKey: keys.stats,
    queryFn: () => unwrap(api.GET('/api/v1/stats/overview')),
    refetchInterval: 30_000,
  })

export const useRequestDetail = (id: string | null) =>
  useQuery({
    queryKey: keys.request(id ?? ''),
    queryFn: () =>
      unwrap(
        api.GET('/api/v1/requests/{request_id}', { params: { path: { request_id: id ?? '' } } }),
      ),
    enabled: id !== null,
  })

export type Decision =
  | { kind: 'approve' | 'reject'; id: string; version: number }
  | { kind: 'assign'; id: string; version: number; volunteerId: string }
  | { kind: 'edit'; id: string; patch: RequestPatch }
  | { kind: 'merge'; id: string; clusterId: string; version?: number }
  | { kind: 'split'; id: string; version?: number }

function send(decision: Decision): Promise<HelpRequest> {
  const params = { path: { request_id: decision.id } }
  switch (decision.kind) {
    case 'approve':
      return unwrap(
        api.POST('/api/v1/requests/{request_id}/approve', {
          params,
          body: { version: decision.version },
        }),
      )
    case 'reject':
      return unwrap(
        api.POST('/api/v1/requests/{request_id}/reject', {
          params,
          body: { version: decision.version },
        }),
      )
    case 'assign':
      return unwrap(
        api.POST('/api/v1/requests/{request_id}/assign', {
          params,
          body: { volunteer_id: decision.volunteerId, version: decision.version },
        }),
      )
    case 'edit':
      return unwrap(api.PATCH('/api/v1/requests/{request_id}', { params, body: decision.patch }))
    case 'merge':
      return unwrap(
        api.POST('/api/v1/requests/{request_id}/merge', {
          params,
          body: { target_cluster_id: decision.clusterId, version: decision.version ?? null },
        }),
      )
    case 'split':
      return unwrap(
        api.POST('/api/v1/requests/{request_id}/not-duplicate', {
          params,
          body: { version: decision.version ?? null },
        }),
      )
  }
}

export function useDecision() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: send,
    onSuccess: (request) => {
      remember(request)
      client.setQueryData<HelpRequest[]>(keys.board, (board) => board && upsert(board, request))
    },
    onSettled: (_data, _error, decision) => {
      void client.invalidateQueries({ queryKey: keys.request(decision.id) })
      if (decision.kind === 'assign') void client.invalidateQueries({ queryKey: keys.volunteers })
      // A merge changes the primary and the rest of the cluster, not only this request.
      if (decision.kind === 'merge' || decision.kind === 'split') {
        void client.invalidateQueries({ queryKey: ['request'] })
      }
    },
  })
}
