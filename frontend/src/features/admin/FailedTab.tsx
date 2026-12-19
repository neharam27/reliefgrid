import { RotateCw } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { EmptyState, ErrorState, Loading, TimeAgo } from '@/components/feedback'
import { Button } from '@/components/ui/button'
import { useFailedMessages, useRetry } from './queries'

/** Messages the worker gave up on. Fix the cause, then send them round again. */
export function FailedTab() {
  const { t } = useTranslation()
  const failed = useFailedMessages()
  const retry = useRetry()

  if (failed.isPending) return <Loading />
  if (failed.isError)
    return <ErrorState message={failed.error.message} onRetry={() => void failed.refetch()} />
  return (
    <section aria-labelledby="failed-heading" className="space-y-3">
      <div>
        <h2 id="failed-heading" className="font-semibold">
          {t('admin.tabs.failed')}
        </h2>
        <p className="text-sm text-dim">{t('admin.failedHelp')}</p>
      </div>
      {retry.isError && (
        <p role="alert" className="text-sm text-danger-ink">
          {retry.error.message}
        </p>
      )}
      {failed.data.length === 0 ? (
        <EmptyState title={t('admin.noFailed')} />
      ) : (
        <ul className="space-y-3">
          {failed.data.map((message) => (
            <li
              key={message.id}
              data-testid="failed-message"
              className="rounded-panel border border-line p-3"
            >
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-dim">
                <span className="num">
                  {message.tracking_code} · {t(`channel.${message.channel}`, message.channel)}
                  {message.sender_phone ? ` · ${message.sender_phone}` : ''}
                </span>
                <span>
                  {t('admin.attempts', { count: message.attempts })} ·{' '}
                  <TimeAgo value={message.received_at} />
                </span>
              </div>
              <p lang="und" className="mt-2 text-sm whitespace-pre-wrap">
                {message.body}
              </p>
              {message.last_error && (
                <p className="num mt-2 rounded-control bg-critical/10 px-2 py-1 text-xs break-words text-danger-ink">
                  {message.last_error}
                </p>
              )}
              <Button
                className="mt-3"
                variant="outline"
                size="sm"
                disabled={retry.isPending}
                onClick={() => retry.mutate(message.id)}
              >
                <RotateCw aria-hidden className="size-3.5" />
                {t('admin.retry')}
              </Button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
