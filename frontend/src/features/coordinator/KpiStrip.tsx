import { useTranslation } from 'react-i18next'
import { KpiCard } from '@/components/metrics'
import { formatDuration } from '@/lib/format'
import { useStats } from './queries'

export function KpiStrip() {
  const { t } = useTranslation()
  const stats = useStats().data
  const c = stats?.counters
  const perHour = stats?.hourly.map((h) => h.created)
  return (
    <div
      className="flex gap-2 overflow-x-auto"
      // A scrolling area must be reachable by keyboard.
      tabIndex={0}
      aria-label={t('kpi.title')}
      role="group"
    >
      <KpiCard label={t('kpi.needsReview')} value={c?.needs_review ?? null} />
      <KpiCard label={t('kpi.open')} value={c?.open ?? null} />
      <KpiCard label={t('kpi.inProgress')} value={c?.in_progress ?? null} />
      <KpiCard
        label={t('kpi.criticalWaiting')}
        value={c?.critical_waiting ?? null}
        hint={t('kpi.criticalHint')}
      />
      <KpiCard label={t('kpi.resolved')} value={c?.resolved ?? null} />
      <KpiCard
        label={t('kpi.medianClaim')}
        value={c?.median_time_to_claim_seconds ?? null}
        format={formatDuration}
      />
      <KpiCard
        label={t('kpi.thisHour')}
        value={perHour?.at(-1) ?? null}
        trend={perHour}
        hint={t('kpi.thisHourHint')}
      />
      <KpiCard label={t('kpi.queue')} value={c?.queue_depth ?? null} hint={t('kpi.queueHint')} />
    </div>
  )
}
