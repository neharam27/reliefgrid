import { CircleAlert, Inbox, WifiOff } from 'lucide-react'
import { useEffect, useState, useSyncExternalStore, type ReactNode } from 'react'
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
  return (
    <div role="alert" className="flex flex-col items-center gap-3 px-6 py-10 text-center">
      <CircleAlert aria-hidden className="size-6 text-danger-ink" />
      <p className="text-sm">{message}</p>
      {onRetry && (
        <Button variant="outline" size="sm" onClick={onRetry}>
          Try again
        </Button>
      )}
    </div>
  )
}

export function Loading({ label = 'Loading' }: { label?: string }) {
  return (
    <div role="status" className="flex items-center justify-center gap-2 px-6 py-10 text-dim">
      <span className="size-4 animate-spin rounded-full border-2 border-line border-t-accent" />
      <span className="text-sm">{label}…</span>
    </div>
  )
}

export type Connection = 'live' | 'connecting' | 'offline'

const DOT: Record<Connection, [string, string]> = {
  live: ['bg-low', 'Live'],
  connecting: ['bg-medium animate-pulse', 'Reconnecting'],
  offline: ['bg-critical', 'Offline'],
}

export function LiveDot({ state }: { state: Connection }) {
  const [color, label] = DOT[state]
  return (
    <span role="status" className="inline-flex items-center gap-1.5 text-xs text-dim">
      <span aria-hidden className={cn('size-2 rounded-full', color)} />
      {label}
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
  const online = useOnline()
  if (online) return null
  return (
    <div
      role="alert"
      className="flex items-center justify-center gap-2 bg-medium px-4 py-2 text-sm font-medium text-black"
    >
      <WifiOff aria-hidden className="size-4" />
      {message ?? 'You are offline. Nothing can be sent until the connection returns.'}
    </div>
  )
}

/** Relative time that keeps itself current. The exact Chennai time is in the tooltip. */
export function TimeAgo({ value, className }: { value: string; className?: string }) {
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
