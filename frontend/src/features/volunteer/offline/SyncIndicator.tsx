import { Check, CloudOff, RefreshCw, TriangleAlert } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { cn } from '@/lib/cn'
import { syncNow, useSyncState } from './sync'
import { useOutbox } from './useLive'
import { useOnline } from '@/components/feedback'

/** In the header: has everything I did reached the control room? Tap to try again. */
export function SyncIndicator() {
  const { t } = useTranslation()
  const items = useOutbox() ?? []
  const { busy, failed } = useSyncState()
  const online = useOnline()
  const waiting = items.filter((i) => i.state === 'pending' || i.state === 'sending').length
  const refused = items.filter((i) => i.state === 'rejected').length

  const [Icon, label, tone] = !online
    ? [
        CloudOff,
        waiting ? t('sync.waiting', { count: waiting }) : t('sync.offline'),
        'text-medium-ink',
      ]
    : busy && waiting
      ? [RefreshCw, t('sync.sending'), 'text-accent']
      : waiting
        ? [RefreshCw, t('sync.waiting', { count: waiting }), 'text-medium-ink']
        : refused
          ? [TriangleAlert, t('sync.notApplied', { count: refused }), 'text-danger-ink']
          : failed
            ? [CloudOff, t('sync.noServer'), 'text-medium-ink']
            : [Check, t('sync.synced'), 'text-low-ink']

  return (
    <button
      type="button"
      onClick={() => void syncNow({ force: true })}
      className={cn('flex min-h-11 items-center gap-1.5 px-2 text-sm font-medium', tone)}
      data-testid="sync-indicator"
    >
      <Icon aria-hidden className={cn('size-4', busy && waiting && 'animate-spin')} />
      <span role="status">{label}</span>
    </button>
  )
}
