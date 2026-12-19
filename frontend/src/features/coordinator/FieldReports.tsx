import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { TimeAgo } from '@/components/feedback'
import { api, unwrap } from '@/lib/api/client'
import type { FieldUpdate } from '@/lib/api/types'
import { STATUS_LABEL } from '@/lib/domain'

/** Photos need the access token, which an <img> cannot send, so they are fetched first. */
function Photo({ url, from }: { url: string; from: string }) {
  const { t } = useTranslation()
  const [volunteerId = '', photoId = ''] = url.split('/').slice(-2)
  const { data, isError } = useQuery({
    queryKey: ['photo', url],
    staleTime: Infinity,
    queryFn: () =>
      unwrap(
        api.GET('/api/v1/uploads/{volunteer_id}/{photo_id}', {
          params: { path: { volunteer_id: volunteerId, photo_id: photoId } },
          parseAs: 'blob',
        }),
      ) as Promise<unknown> as Promise<Blob>,
  })
  const [source, setSource] = useState<string>()

  useEffect(() => {
    if (!data) return
    const made = URL.createObjectURL(data)
    setSource(made)
    return () => URL.revokeObjectURL(made)
  }, [data])

  if (isError) return <p className="text-danger-ink">{t('field.photoFailed')}</p>
  if (!source) return <p className="text-dim">{t('field.photoLoading')}</p>
  return (
    <a href={source} target="_blank" rel="noreferrer">
      <img
        src={source}
        alt={t('field.photoFrom', { name: from })}
        className="mt-1 max-h-48 rounded-control"
      />
    </a>
  )
}

/** Notes and photos from the volunteer, and anything of theirs that was not accepted. */
export function FieldReports({ updates }: { updates: FieldUpdate[] }) {
  const { t } = useTranslation()
  const worth = updates.filter((u) => u.note || u.photo_url || u.result === 'rejected')
  if (worth.length === 0) return null
  return (
    <section aria-label={t('field.title')}>
      <h3 className="mb-1 text-xs font-medium text-dim">{t('field.title')}</h3>
      <ul className="space-y-2">
        {worth.map((update) => (
          <li key={update.id} className="rounded-control border border-line p-2 text-xs">
            <span className="font-medium">{update.volunteer_name}</span>
            <span className="text-dim">
              {' '}
              · {STATUS_LABEL[update.new_status]} ·{' '}
              <TimeAgo value={update.client_time} className="text-dim" />
            </span>
            {update.result === 'rejected' && (
              <span className="text-danger-ink"> · {t('mine.notApplied').toLowerCase()}</span>
            )}
            {update.note && <p className="mt-0.5">{update.note}</p>}
            {update.photo_url && <Photo url={update.photo_url} from={update.volunteer_name} />}
          </li>
        ))}
      </ul>
    </section>
  )
}
