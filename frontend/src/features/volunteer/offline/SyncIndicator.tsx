import { Check, CloudOff, RefreshCw, TriangleAlert } from 'lucide-react'
import { cn } from '@/lib/cn'
import { syncNow, useSyncState } from './sync'
import { useOutbox } from './useLive'
import { useOnline } from '@/components/feedback'

/** In the header: has everything I did reached the control room? Tap to try again. */
export function SyncIndicator() {
  const items = useOutbox() ?? []
  const { busy, failed } = useSyncState()
  const online = useOnline()
  const waiting = items.filter((i) => i.state === 'pending' || i.state === 'sending').length
  const refused = items.filter((i) => i.state === 'rejected').length

  const [Icon, label, tone] = !online
    ? [CloudOff, waiting ? `${waiting} waiting` : 'Offline', 'text-medium-ink']
    : busy && waiting
      ? [RefreshCw, 'Sending', 'text-accent']
      : waiting
        ? [RefreshCw, `${waiting} waiting`, 'text-medium-ink']
        : refused
          ? [TriangleAlert, `${refused} not applied`, 'text-danger-ink']
          : failed
            ? [CloudOff, 'Not reaching server', 'text-medium-ink']
            : [Check, 'Synced', 'text-low-ink']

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
