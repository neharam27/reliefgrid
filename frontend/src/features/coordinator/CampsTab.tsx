import { EmptyState, ErrorState, Loading } from '@/components/feedback'
import type { Camp } from '@/lib/api/types'
import { useCamps } from './queries'

/** Inventory keys such as `water_litres` read as plain words. */
export const supplyName = (key: string) =>
  key.replace(/_(litres|kg|units|packs|count)$/, '').replaceAll('_', ' ')

export function CampsTab({ onFocus }: { onFocus: (camp: Camp) => void }) {
  const camps = useCamps()
  if (camps.isPending) return <Loading label="Loading camps" />
  if (camps.isError)
    return <ErrorState message={camps.error.message} onRetry={() => void camps.refetch()} />
  if (camps.data.length === 0) return <EmptyState title="No relief camps yet" />

  return (
    <ul className="h-full space-y-1 overflow-y-auto p-2">
      {camps.data.map((camp) => {
        const share = camp.capacity
          ? Math.min(100, Math.round((camp.occupancy / camp.capacity) * 100))
          : 0
        return (
          <li key={camp.id}>
            <button
              onClick={() => onFocus(camp)}
              className="block w-full rounded-control border border-line px-3 py-2 text-left hover:bg-accent/10"
            >
              <span className="flex justify-between gap-2 text-sm font-medium">
                {camp.name}
                <span className="num text-dim">{share}%</span>
              </span>
              <span className="text-xs text-dim">{camp.area ?? camp.address}</span>
              <span
                role="meter"
                aria-label={`${camp.name} occupancy`}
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
                      share >= 90
                        ? 'var(--u-critical)'
                        : share >= 70
                          ? 'var(--u-medium)'
                          : 'var(--accent)',
                  }}
                />
              </span>
              <span className="num mt-1 flex justify-between text-xs text-dim">
                <span>
                  {camp.occupancy} / {camp.capacity} places
                </span>
                <span>{camp.free} free</span>
              </span>
              {camp.low_items.length > 0 && (
                <span className="mt-1 block text-xs text-high-ink">
                  Running low: {camp.low_items.map(supplyName).join(', ')}
                </span>
              )}
            </button>
          </li>
        )
      })}
    </ul>
  )
}
