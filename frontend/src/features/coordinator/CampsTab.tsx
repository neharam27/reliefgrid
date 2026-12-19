import { TriangleAlert } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { EmptyState, ErrorState, Loading } from '@/components/feedback'
import { supplyName } from '@/features/camps/supplies'
import type { Camp } from '@/lib/api/types'
import { cn } from '@/lib/cn'
import { formatNumber } from '@/lib/format'
import { NEARLY_FULL } from './campAlerts'
import { useCamps } from './queries'

/** Inventory keys such as `water_litres` read as plain words. */
export { supplyName }

type Filter = 'all' | 'full' | 'low' | 'space'

const FILTERS: Filter[] = ['all', 'full', 'low', 'space']

const isFull = (camp: Camp) => camp.is_open && camp.free === 0
const matches: Record<Filter, (camp: Camp) => boolean> = {
  all: () => true,
  full: isFull,
  low: (camp) => camp.low_items.length > 0,
  space: (camp) => camp.is_open && camp.free > 0,
}

export function CampsTab({ onFocus }: { onFocus: (camp: Camp) => void }) {
  const { t } = useTranslation()
  const camps = useCamps()
  const [filter, setFilter] = useState<Filter>('all')

  const shown = useMemo(
    () =>
      (camps.data ?? [])
        .filter(matches[filter])
        // The fullest first: those are the ones a coordinator has to act on.
        .sort((a, b) => b.occupancy / (b.capacity || 1) - a.occupancy / (a.capacity || 1)),
    [camps.data, filter],
  )

  if (camps.isPending) return <Loading label={t('camps.loading')} />
  if (camps.isError)
    return <ErrorState message={camps.error.message} onRetry={() => void camps.refetch()} />
  if (camps.data.length === 0) return <EmptyState title={t('camps.none')} />

  const count = (f: Filter) => camps.data.filter(matches[f]).length
  return (
    <div className="flex h-full flex-col">
      <div role="group" aria-label={t('camps.filter')} className="flex flex-wrap gap-1.5 p-2">
        {FILTERS.map((name) => (
          <button
            key={name}
            type="button"
            aria-pressed={filter === name}
            onClick={() => setFilter(name)}
            className={cn(
              'rounded-full border px-3 py-1 text-xs font-medium',
              filter === name ? 'border-accent bg-accent/15 text-ink' : 'border-line text-dim',
            )}
          >
            {t(`camps.filters.${name}`)} <span className="num">{formatNumber(count(name))}</span>
          </button>
        ))}
      </div>
      {shown.length === 0 ? (
        <EmptyState title={t('camps.noneMatch')} />
      ) : (
        <ul className="min-h-0 flex-1 space-y-1 overflow-y-auto p-2 pt-0" data-testid="camp-list">
          {shown.map((camp) => (
            <CampRow key={camp.id} camp={camp} onFocus={onFocus} />
          ))}
        </ul>
      )}
    </div>
  )
}

function CampRow({ camp, onFocus }: { camp: Camp; onFocus: (camp: Camp) => void }) {
  const { t } = useTranslation()
  const ratio = camp.capacity ? camp.occupancy / camp.capacity : 0
  const share = Math.min(100, Math.round(ratio * 100))
  return (
    <li>
      <button
        onClick={() => onFocus(camp)}
        data-testid={`camp-${camp.id}`}
        data-full={isFull(camp)}
        className="block w-full rounded-control border border-line px-3 py-2 text-left hover:bg-accent/10"
      >
        <span className="flex justify-between gap-2 text-sm font-medium">
          {camp.name}
          <span className="num text-dim">{share}%</span>
        </span>
        <span className="text-xs text-dim">
          {camp.area ?? camp.address}
          {!camp.is_open && ` · ${t('status_page.availability.closed')}`}
        </span>
        <span
          role="meter"
          aria-label={t('camps.occupancyOf', { name: camp.name })}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={share}
          className="mt-1.5 block h-1.5 overflow-hidden rounded-full bg-line"
        >
          <span
            className="block h-full rounded-full"
            style={{
              width: `${share}%`,
              background:
                ratio >= 0.9
                  ? 'var(--u-critical)'
                  : ratio >= NEARLY_FULL - 0.15
                    ? 'var(--u-medium)'
                    : 'var(--accent)',
            }}
          />
        </span>
        <span className="num mt-1 flex justify-between text-xs text-dim">
          <span>{t('camps.places', { occupancy: camp.occupancy, capacity: camp.capacity })}</span>
          <span>
            {camp.over_capacity
              ? t('camps.over', { n: camp.occupancy - camp.capacity })
              : t('camps.free', { n: camp.free })}
          </span>
        </span>
        {camp.low_items.length > 0 && (
          <span className="mt-1 flex items-center gap-1 text-xs text-high-ink">
            <TriangleAlert aria-hidden className="size-3.5" />
            {t('camps.runningLow', { items: camp.low_items.map(supplyName).join(', ') })}
          </span>
        )}
      </button>
    </li>
  )
}
