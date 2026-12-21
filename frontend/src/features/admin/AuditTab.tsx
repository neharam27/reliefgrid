import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { EmptyState, ErrorState, Loading } from '@/components/feedback'
import { Input, Select } from '@/components/ui/field'
import { formatDateTime } from '@/lib/format'
import { useAudit, type AuditFilters } from './queries'

const ENTITIES = ['help_request', 'camp', 'user', 'organization', 'raw_message'] as const
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

/** What changed, as "field: before → after" for each field the event touched. */
function Changes({ before, after }: { before: object | null; after: object | null }) {
  const keys = [...new Set([...Object.keys(before ?? {}), ...Object.keys(after ?? {})])]
  if (keys.length === 0) return <span className="text-dim">–</span>
  const show = (value: unknown) =>
    value === undefined || value === null ? '–' : JSON.stringify(value)
  return (
    <ul className="space-y-0.5">
      {keys.map((key) => (
        <li key={key} className="num text-xs break-words">
          <span className="text-dim">{key}:</span>{' '}
          {before && key in before && <>{show((before as Record<string, unknown>)[key])} → </>}
          {show((after as Record<string, unknown> | null)?.[key])}
        </li>
      ))}
    </ul>
  )
}

export function AuditTab() {
  const { t } = useTranslation()
  const [filters, setFilters] = useState<AuditFilters>({ entityType: '', entityId: '', action: '' })
  const idOk = filters.entityId === '' || UUID.test(filters.entityId.trim())
  const audit = useAudit({ ...filters, entityId: idOk ? filters.entityId.trim() : '' })

  return (
    <section aria-labelledby="audit-heading" className="space-y-4">
      <h2 id="audit-heading" className="sr-only">
        {t('admin.tabs.audit')}
      </h2>
      <div className="flex flex-wrap items-end gap-3">
        <label className="text-sm">
          {t('admin.entityType')}
          <Select
            className="mt-1 w-48"
            value={filters.entityType}
            onChange={(e) => setFilters({ ...filters, entityType: e.target.value })}
          >
            <option value="">{t('common.all')}</option>
            {ENTITIES.map((entity) => (
              <option key={entity} value={entity}>
                {t(`entity.${entity}`)}
              </option>
            ))}
          </Select>
        </label>
        <label className="text-sm">
          {t('admin.entityId')}
          <Input
            className="mt-1 w-80"
            aria-invalid={!idOk}
            placeholder="00000000-0000-0000-0000-000000000000"
            value={filters.entityId}
            onChange={(e) => setFilters({ ...filters, entityId: e.target.value })}
          />
        </label>
        <label className="text-sm">
          {t('admin.action')}
          <Input
            className="mt-1 w-40"
            // eslint-disable-next-line i18next/no-literal-string -- the value as stored
            placeholder="updated"
            value={filters.action}
            onChange={(e) => setFilters({ ...filters, action: e.target.value })}
          />
        </label>
      </div>
      {!idOk && <p className="text-sm text-danger-ink">{t('admin.errors.uuid')}</p>}

      {audit.isPending ? (
        <Loading />
      ) : audit.isError ? (
        <ErrorState message={audit.error.message} onRetry={() => void audit.refetch()} />
      ) : audit.data.length === 0 ? (
        <EmptyState title={t('admin.noEvents')} />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[52rem] text-sm">
            <thead>
              <tr className="text-left text-xs text-dim">
                {['admin.when', 'admin.who', 'admin.what', 'admin.action', 'admin.changes'].map(
                  (key) => (
                    <th key={key} scope="col" className="px-2 py-2 font-medium">
                      {t(key)}
                    </th>
                  ),
                )}
              </tr>
            </thead>
            <tbody>
              {audit.data.map((row) => (
                <tr key={row.id} className="border-t border-line align-top" data-testid="audit-row">
                  <td className="num px-2 py-2 whitespace-nowrap">
                    {formatDateTime(row.created_at)}
                  </td>
                  <td className="px-2 py-2">{row.actor ?? t('admin.system')}</td>
                  <td className="px-2 py-2">
                    <span className="block">{t(`entity.${row.entity_type}`, row.entity_type)}</span>
                    <button
                      type="button"
                      className="num text-xs text-accent underline"
                      onClick={() =>
                        setFilters({
                          ...filters,
                          entityType: row.entity_type,
                          entityId: row.entity_id,
                        })
                      }
                      title={t('admin.onlyThis')}
                    >
                      {row.entity_id.slice(0, 8)}
                    </button>
                  </td>
                  <td className="px-2 py-2">{row.action}</td>
                  <td className="px-2 py-2">
                    <Changes before={row.before} after={row.after} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
