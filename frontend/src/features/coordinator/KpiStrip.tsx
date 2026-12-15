import { KpiCard } from '@/components/metrics'
import { formatDuration } from '@/lib/format'
import { useStats } from './queries'

export function KpiStrip() {
  const stats = useStats().data
  const c = stats?.counters
  const perHour = stats?.hourly.map((h) => h.created)
  return (
    <div className="flex gap-2 overflow-x-auto" aria-label="Key figures" role="group">
      <KpiCard label="Needs review" value={c?.needs_review ?? null} />
      <KpiCard label="Open" value={c?.open ?? null} />
      <KpiCard label="In progress" value={c?.in_progress ?? null} />
      <KpiCard
        label="Critical waiting"
        value={c?.critical_waiting ?? null}
        hint="Critical and not yet claimed"
      />
      <KpiCard label="Resolved" value={c?.resolved ?? null} />
      <KpiCard
        label="Median time to claim"
        value={c?.median_time_to_claim_seconds ?? null}
        format={formatDuration}
      />
      <KpiCard
        label="Reports this hour"
        value={perHour?.at(-1) ?? null}
        trend={perHour}
        hint="Reports received in the current hour, with the last 24 hours behind"
      />
      <KpiCard
        label="Queue depth"
        value={c?.queue_depth ?? null}
        hint="Reports received but not yet processed"
      />
    </div>
  )
}
