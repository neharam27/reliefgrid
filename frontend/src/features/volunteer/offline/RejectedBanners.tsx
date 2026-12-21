import { X } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import { db, type OutboxItem } from '@/lib/db'
import { STATUS_LABEL } from '@/lib/domain'
import { syncReason } from '@/lib/serverText'
import { useOutbox } from './useLive'

/** One red banner per task whose changes the server refused, until it is dismissed. */
export function RejectedBanners() {
  const { t } = useTranslation()
  const refused = (useOutbox() ?? []).filter((item) => item.state === 'rejected')
  const byTask = new Map<string, OutboxItem[]>()
  for (const item of refused) {
    byTask.set(item.request_id, [...(byTask.get(item.request_id) ?? []), item])
  }
  return [...byTask].map(([requestId, items]) => {
    const last = items.at(-1)
    if (!last) return null
    return (
      <div
        key={requestId}
        role="alert"
        className="flex items-start gap-2 border-b border-critical/50 bg-critical/15 px-4 py-2 text-sm"
      >
        <p className="flex-1">
          <span className="font-semibold text-danger-ink">
            {items.length > 1
              ? t('sync.manyNotApplied', { count: items.length })
              : last.note_only
                ? t('sync.noteNotApplied')
                : t('sync.statusNotApplied', { status: STATUS_LABEL[last.new_status] })}
          </span>{' '}
          {t('sync.for')}{' '}
          <Link className="underline" to={`/volunteer/tasks/${requestId}`}>
            {last.label}
          </Link>
          . {t('sync.serverSays')} {syncReason(last.reason ?? '')}
        </p>
        <button
          type="button"
          aria-label={t('common.dismiss')}
          className="-mr-2 flex size-11 items-center justify-center"
          onClick={() => void db.outbox.bulkDelete(items.map((item) => item.id))}
        >
          <X aria-hidden className="size-4" />
        </button>
      </div>
    )
  })
}
