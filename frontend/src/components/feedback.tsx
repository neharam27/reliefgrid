import { CircleAlert, Inbox, WifiOff } from 'lucide-react'
import { useEffect, useState, useSyncExternalStore, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { cn } from '@/lib/cn'
import { formatDateTime, timeAgo } from '@/lib/format'
import { Button } from './ui/button'

export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-2 px-6 py-10 text-center">
      <Inbox aria-hidden className="size-6 text-dim" />
      <p className="font-medium">{title}</p>
      {children && <p className="text-sm text-dim">{children}</p>}
    </div>
  )
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  const { t } = useTranslation()
  return (
    <div role="alert" className="flex flex-col items-center gap-3 px-6 py-10 text-center">
      <CircleAlert aria-hidden className="size-6 text-danger-ink" />
      <p className="text-sm">{message}</p>
      {onRetry && (
        <Button variant="outline" size="sm" onClick={onRetry}>
          {t('common.tryAgain')}
        </Button>
      )}
    </div>
  )
}

export function Loading({ label }: { label?: string }) {
  const { t } = useTranslation()
  return (
    <div role="status" className="flex items-center justify-center gap-2 px-6 py-10 text-dim">
      <span className="size-4 animate-spin rounded-full border-2 border-line border-t-accent" />
      <span className="text-sm">{label ?? t('common.loading')}…</span>
    </div>
  )
}

export type Connection = 'live' | 'connecting' | 'offline'

const DOT: Record<Connection, [string, string]> = {
  live: ['bg-low', 'connection.live'],
  connecting: ['bg-medium animate-pulse', 'connection.connecting'],
  offline: ['bg-critical', 'connection.offline'],
}

export function LiveDot({ state }: { state: Connection }) {
  const { t } = useTranslation()
  const [color, label] = DOT[state]
  return (
    <span role="status" className="inline-flex items-center gap-1.5 text-xs text-dim">
      <span aria-hidden className={cn('size-2 rounded-full', color)} />
      {t(label)}
    </span>
  )
}

const subscribeOnline = (changed: () => void) => {
  window.addEventListener('online', changed)
  window.addEventListener('offline', changed)
  return () => {
    window.removeEventListener('online', changed)
    window.removeEventListener('offline', changed)
  }
}

export const useOnline = () => useSyncExternalStore(subscribeOnline, () => navigator.onLine)

export function OfflineBanner({ message }: { message?: string }) {
  const { t } = useTranslation()
  const online = useOnline()
  if (online) return null
  return (
    <div
      role="status"
      className="flex items-center justify-center gap-2 bg-medium px-4 py-2 text-sm font-medium text-black"
    >
      <WifiOff aria-hidden className="size-4" />
      {message ?? t('offline.banner')}
    </div>
  )
}

/** Relative time that keeps itself current. The exact Chennai time is in the tooltip. */
export function TimeAgo({ value, className }: { value: string; className?: string }) {
  useTranslation() // re-renders when the language changes
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 5000)
    return () => clearInterval(timer)
  }, [])
  return (
    <time dateTime={value} title={formatDateTime(value)} className={cn('num', className)}>
      {timeAgo(value, now)}
    </time>
  )
}
