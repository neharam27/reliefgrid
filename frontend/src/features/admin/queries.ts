import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap } from '@/lib/api/client'
import type { UserCreate, UserUpdate } from '@/lib/api/types'

export interface UserFilters {
  q: string
  role: '' | 'coordinator' | 'volunteer' | 'camp_manager' | 'admin'
  active: '' | 'true' | 'false'
}

export const adminKeys = {
  users: ['admin', 'users'] as const,
  orgs: ['admin', 'organizations'] as const,
  failed: ['admin', 'failed'] as const,
  audit: ['admin', 'audit'] as const,
  camps: ['camps'] as const,
}

export const useUsers = (filters: UserFilters) =>
  useQuery({
    queryKey: [...adminKeys.users, filters],
    queryFn: () =>
      unwrap(
        api.GET('/api/v1/admin/users', {
          params: {
            query: {
              ...(filters.q.trim() ? { q: filters.q.trim() } : {}),
              ...(filters.role ? { role: filters.role } : {}),
              ...(filters.active ? { is_active: filters.active === 'true' } : {}),
              limit: 200,
            },
          },
        }),
      ),
  })

export const useOrganizations = () =>
  useQuery({
    queryKey: adminKeys.orgs,
    queryFn: () => unwrap(api.GET('/api/v1/admin/organizations')),
  })

export const useAllCamps = () =>
  useQuery({
    queryKey: adminKeys.camps,
    queryFn: () => unwrap(api.GET('/api/v1/camps')),
    staleTime: 30_000,
  })

export function useUserActions() {
  const client = useQueryClient()
  // Returned, so a caller's own onSuccess runs once the list shows the new values.
  const refresh = () =>
    Promise.all([
      client.invalidateQueries({ queryKey: adminKeys.users }),
      client.invalidateQueries({ queryKey: adminKeys.orgs }),
    ])
  const create = useMutation({
    mutationFn: (body: UserCreate) => unwrap(api.POST('/api/v1/admin/users', { body })),
    onSuccess: refresh,
  })
  const update = useMutation({
    mutationFn: ({ id, body }: { id: string; body: UserUpdate }) =>
      unwrap(
        api.PATCH('/api/v1/admin/users/{user_id}', { params: { path: { user_id: id } }, body }),
      ),
    onSuccess: refresh,
  })
  return { create, update }
}

export function useOrganizationActions() {
  const client = useQueryClient()
  const refresh = () => void client.invalidateQueries({ queryKey: adminKeys.orgs })
  const create = useMutation({
    mutationFn: (name: string) =>
      unwrap(api.POST('/api/v1/admin/organizations', { body: { name } })),
    onSuccess: refresh,
  })
  const rename = useMutation({
    mutationFn: ({ id, name }: { id: string; name: string }) =>
      unwrap(
        api.PATCH('/api/v1/admin/organizations/{organization_id}', {
          params: { path: { organization_id: id } },
          body: { name },
        }),
      ),
    onSuccess: refresh,
  })
  return { create, rename }
}

export const useFailedMessages = () =>
  useQuery({
    queryKey: adminKeys.failed,
    queryFn: () => unwrap(api.GET('/api/v1/admin/failed-messages')),
    refetchInterval: 15_000,
  })

export function useRetry() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (id: string) =>
      unwrap(
        api.POST('/api/v1/admin/failed-messages/{message_id}/retry', {
          params: { path: { message_id: id } },
        }),
      ),
    onSuccess: () => void client.invalidateQueries({ queryKey: adminKeys.failed }),
  })
}

export interface AuditFilters {
  entityType: string
  entityId: string
  action: string
}

export const useAudit = (filters: AuditFilters) =>
  useQuery({
    queryKey: [...adminKeys.audit, filters],
    queryFn: () =>
      unwrap(
        api.GET('/api/v1/admin/audit', {
          params: {
            query: {
              ...(filters.entityType ? { entity_type: filters.entityType } : {}),
              ...(filters.entityId ? { entity_id: filters.entityId } : {}),
              ...(filters.action ? { action: filters.action.trim() } : {}),
              limit: 100,
            },
          },
        }),
      ),
  })
