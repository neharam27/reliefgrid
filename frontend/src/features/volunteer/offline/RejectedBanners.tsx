import { X } from 'lucide-react'
import { Link } from 'react-router'
import { db, type OutboxItem } from '@/lib/db'
import { STATUS_LABEL } from '@/lib/domain'
import { useOutbox } from './useLive'

/** One red banner per task whose changes the server refused, until it is dismissed. */
export function RejectedBanners() {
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
            {items.length === 1
              ? `${last.note_only ? 'Your note' : `“${STATUS_LABEL[last.new_status]}”`} was not applied`
              : `${items.length} changes were not applied`}
          </span>{' '}
          for{' '}
          <Link className="underline" to={`/volunteer/tasks/${requestId}`}>
            {last.label}
          </Link>
          . Server says: {last.reason}
        </p>
        <button
          type="button"
          aria-label="Dismiss"
          className="-mr-2 flex size-11 items-center justify-center"
          onClick={() => void db.outbox.bulkDelete(items.map((item) => item.id))}
        >
          <X aria-hidden className="size-4" />
        </button>
      </div>
    )
  })
}
