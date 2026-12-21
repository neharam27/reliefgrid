import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap } from '@/lib/api/client'
import type { CampDetail, CampPatch, InventoryPut } from '@/lib/api/types'

export const campKeys = { mine: ['camp', 'mine'] as const }

/** The camp this manager looks after. `paused` stops the refresh while a change is on its way. */
export const useMyCamp = (paused: boolean) =>
  useQuery({
    queryKey: campKeys.mine,
    queryFn: () => unwrap(api.GET('/api/v1/camps/mine')),
    refetchInterval: paused ? false : 30_000,
    retry: (count, error) => count < 2 && (error as { status?: number }).status !== 404,
  })

export function useCampChanges(campId: string) {
  const client = useQueryClient()
  const keep = (camp: Partial<CampDetail>) =>
    client.setQueryData<CampDetail>(campKeys.mine, (old) => old && { ...old, ...camp })

  const patch = useMutation({
    mutationFn: (body: CampPatch) =>
      unwrap(api.PATCH('/api/v1/camps/{camp_id}', { params: { path: { camp_id: campId } }, body })),
    onSuccess: keep,
  })
  const stock = useMutation({
    mutationFn: (body: InventoryPut) =>
      unwrap(
        api.PUT('/api/v1/camps/{camp_id}/inventory', {
          params: { path: { camp_id: campId } },
          body,
        }),
      ),
    onSuccess: keep,
  })
  const remove = useMutation({
    mutationFn: (item: string) =>
      unwrap(
        api.DELETE('/api/v1/camps/{camp_id}/inventory', {
          params: { path: { camp_id: campId }, query: { item } },
        }),
      ),
    onSuccess: keep,
  })
  return { patch, stock, remove }
}
