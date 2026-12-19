import { useVirtualizer } from '@tanstack/react-virtual'
import { Search } from 'lucide-react'
import { useMemo, useRef } from 'react'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router'
import { EmptyState } from '@/components/feedback'
import { Input, Select } from '@/components/ui/field'
import type { HelpRequest } from '@/lib/api/types'
import { NEEDS, STATUS_LABEL, URGENCY } from '@/lib/domain'
import { applyFilters, type BoardFilters } from './board'
import { RequestRow } from './RequestRow'
import { useDashboard } from './state'

const ROW_HEIGHT = 112

export function useFilters(): [BoardFilters, (change: Partial<BoardFilters>) => void] {
  const [params, setParams] = useSearchParams()
  const filters: BoardFilters = {
    status: params.get('status') ?? '',
    urgency: params.get('urgency') ?? '',
    need: params.get('need') ?? '',
    q: params.get('q') ?? '',
  }
  const change = (patch: Partial<BoardFilters>) =>
    setParams(
      (current) => {
        const next = new URLSearchParams(current)
        for (const [key, value] of Object.entries(patch)) {
          if (value) next.set(key, value)
          else next.delete(key)
        }
        return next
      },
      { replace: true },
    )
  return [filters, change]
}

export function RequestsTab({ board }: { board: HelpRequest[] }) {
  const { t } = useTranslation()
  const [filters, change] = useFilters()
  const { selectedId, select, hover } = useDashboard()
  const rows = useMemo(() => applyFilters(board, filters), [board, filters])
  const scroller = useRef<HTMLDivElement>(null)
  const virtual = useVirtualizer({
    count: rows.length,
    getScrollElement: () => scroller.current,
    estimateSize: () => ROW_HEIGHT,
    overscan: 6,
  })

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="space-y-2 border-b border-line p-3">
        <div className="relative">
          <Search aria-hidden className="absolute top-3 left-3 size-4 text-dim" />
          <Input
            aria-label={t('requests.search')}
            placeholder={t('requests.searchHint')}
            className="pl-9"
            value={filters.q}
            onChange={(e) => change({ q: e.target.value })}
          />
        </div>
        <div className="grid grid-cols-3 gap-2">
          <Select
            aria-label={t('requests.status')}
            value={filters.status}
            onChange={(e) => change({ status: e.target.value })}
          >
            <option value="">{t('requests.active')}</option>
            <option value="all">{t('requests.everything')}</option>
            {Object.entries(STATUS_LABEL).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </Select>
          <Select
            aria-label={t('requests.urgency')}
            value={filters.urgency}
            onChange={(e) => change({ urgency: e.target.value })}
          >
            <option value="">{t('requests.anyUrgency')}</option>
            {Object.entries(URGENCY).map(([value, { label }]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </Select>
          <Select
            aria-label={t('requests.need')}
            value={filters.need}
            onChange={(e) => change({ need: e.target.value })}
          >
            <option value="">{t('requests.anyNeed')}</option>
            {Object.entries(NEEDS).map(([value, { label }]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </Select>
        </div>
        <p className="num text-xs text-dim" aria-live="polite">
          {t('requests.count', { count: rows.length })}
        </p>
      </div>

      <div ref={scroller} className="min-h-0 flex-1 overflow-y-auto" data-testid="request-list">
        {rows.length === 0 ? (
          <EmptyState title={t('requests.noMatch')}>{t('requests.noMatchHint')}</EmptyState>
        ) : (
          <div style={{ height: virtual.getTotalSize(), position: 'relative' }}>
            {virtual.getVirtualItems().map((item) => {
              const request = rows[item.index]
              if (!request) return null
              return (
                <div
                  key={request.id}
                  className="absolute inset-x-0 px-2"
                  style={{ height: item.size, transform: `translateY(${item.start}px)` }}
                >
                  <RequestRow
                    request={request}
                    selected={request.id === selectedId}
                    onSelect={select}
                    onHover={hover}
                  />
                </div>
              )
            })}
          </div>
        )}
      </div>
    </div>
  )
}
