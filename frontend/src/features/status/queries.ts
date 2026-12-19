import { useQuery } from '@tanstack/react-query'
import { api, unwrap } from '@/lib/api/client'

/** What anyone may see: counts and camp space. Refreshed often, since it is cached briefly. */
export const usePublicStatus = () =>
  useQuery({
    queryKey: ['public-status'],
    queryFn: () => unwrap(api.GET('/api/v1/public/status')),
    refetchInterval: 20_000,
  })
