import { useQuery } from '@tanstack/react-query'
import { Check } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Link, useParams } from 'react-router'
import { useTheme } from '@/app/theme'
import { ErrorState, Loading, TimeAgo } from '@/components/feedback'
import { LanguageToggle } from '@/components/LanguageToggle'
import { api, ApiError, unwrap } from '@/lib/api/client'
import type { IntakeStatus } from '@/lib/api/types'
import { cn } from '@/lib/cn'

type Public = IntakeStatus['status']

/** Each step's words are in the locale files, under `track.steps.<status>`. */
export const TIMELINE: { status: Public }[] = [
  { status: 'received' },
  { status: 'processing' },
  { status: 'in_review' },
  { status: 'open' },
  { status: 'claimed' },
  { status: 'en_route' },
  { status: 'on_site' },
  { status: 'resolved' },
]

const SIDE = new Set<Public>(['could_not_reach', 'closed'])

/** Where a status sits in the timeline, or -1 for those that sit outside it. */
export const position = (status: Public) => TIMELINE.findIndex((t) => t.status === status)

export function Component() {
  const { t } = useTranslation()
  useTheme('field')
  const { id = '' } = useParams()
  const status = useQuery({
    queryKey: ['track', id],
    queryFn: () =>
      unwrap(
        api.GET('/api/v1/intake/{tracking_id}/status', { params: { path: { tracking_id: id } } }),
      ),
    refetchInterval: 10_000,
    retry: (count, error) => !(error instanceof ApiError && error.status < 500) && count < 2,
  })

  if (status.isPending) return <Loading label={t('track.checking')} />
  if (status.isError) {
    const notFound = status.error instanceof ApiError && status.error.status === 404
    return (
      <ErrorState
        message={notFound ? t('track.notFound') : status.error.message}
        onRetry={() => void status.refetch()}
      />
    )
  }
  const current = position(status.data.status)
  return (
    <main className="mx-auto max-w-md px-4 py-8" data-testid="track">
      <div className="flex items-center justify-between">
        <Link to="/" className="text-sm text-accent">
          ← ReliefGrid
        </Link>
        <LanguageToggle />
      </div>
      <h1 className="mt-4 text-2xl font-semibold">{t('track.title')}</h1>
      <p className="num text-dim">
        {status.data.tracking_code} · {t('track.updated')}{' '}
        <TimeAgo value={status.data.updated_at} />
      </p>
      {SIDE.has(status.data.status) && (
        <p role="status" className="mt-4 rounded-panel border border-line bg-elev p-3">
          {t(`track.side.${status.data.status}`)}
        </p>
      )}
      <ol className="mt-6 space-y-4" aria-label={t('track.progress')}>
        {TIMELINE.map((step, i) => {
          const done = current > i
          const now = current === i
          return (
            <li
              key={step.status}
              aria-current={now ? 'step' : undefined}
              className={cn('flex gap-3', !done && !now && 'text-dim')}
            >
              <span
                aria-hidden
                className={cn(
                  'mt-0.5 grid size-6 shrink-0 place-items-center rounded-full border text-xs',
                  done && 'border-low bg-low text-black',
                  now && 'border-accent bg-accent text-accent-ink',
                )}
              >
                {done ? <Check className="size-3.5" /> : i + 1}
              </span>
              <span>
                <span className="block font-medium">
                  {t(`track.steps.${step.status}.label`)}
                  {now && <span className="sr-only"> {t('track.now')}</span>}
                </span>
                {now && (
                  <span className="text-sm text-dim">{t(`track.steps.${step.status}.note`)}</span>
                )}
              </span>
            </li>
          )
        })}
      </ol>
    </main>
  )
}
