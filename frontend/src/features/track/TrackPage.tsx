import { useQuery } from '@tanstack/react-query'
import { Check } from 'lucide-react'
import { Link, useParams } from 'react-router'
import { useTheme } from '@/app/theme'
import { ErrorState, Loading, TimeAgo } from '@/components/feedback'
import { api, ApiError, unwrap } from '@/lib/api/client'
import type { IntakeStatus } from '@/lib/api/types'
import { cn } from '@/lib/cn'

type Public = IntakeStatus['status']

export const TIMELINE: { status: Public; label: string; note: string }[] = [
  { status: 'received', label: 'Received', note: 'Your report is safely stored.' },
  {
    status: 'processing',
    label: 'Being read',
    note: 'We are working out what is needed and where.',
  },
  { status: 'in_review', label: 'With a coordinator', note: 'A person is checking your report.' },
  {
    status: 'open',
    label: 'Looking for a volunteer',
    note: 'Volunteers nearby can see your request.',
  },
  { status: 'claimed', label: 'A volunteer is on it', note: 'Someone has taken your request.' },
  { status: 'en_route', label: 'Help is on the way', note: 'The volunteer is travelling to you.' },
  { status: 'on_site', label: 'Help has arrived', note: 'The volunteer is with you.' },
  { status: 'resolved', label: 'Done', note: 'Your request is marked as resolved.' },
]

const SIDE: Partial<Record<Public, string>> = {
  could_not_reach: 'The volunteer could not reach you. We are sending someone else.',
  closed: 'This report was closed. If you still need help, send a new report.',
}

/** Where a status sits in the timeline, or -1 for those that sit outside it. */
export const position = (status: Public) => TIMELINE.findIndex((t) => t.status === status)

export function Component() {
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

  if (status.isPending) return <Loading label="Checking your request" />
  if (status.isError) {
    const notFound = status.error instanceof ApiError && status.error.status === 404
    return (
      <ErrorState
        message={
          notFound ? 'We could not find that report. Check the link or code.' : status.error.message
        }
        onRetry={() => void status.refetch()}
      />
    )
  }
  const current = position(status.data.status)
  return (
    <main className="mx-auto max-w-md px-4 py-8" data-testid="track">
      <Link to="/" className="text-sm text-accent">
        ← ReliefGrid
      </Link>
      <h1 className="mt-4 text-2xl font-semibold">Your request</h1>
      <p className="num text-dim">
        {status.data.tracking_code} · updated <TimeAgo value={status.data.updated_at} />
      </p>
      {SIDE[status.data.status] && (
        <p role="status" className="mt-4 rounded-panel border border-line bg-elev p-3">
          {SIDE[status.data.status]}
        </p>
      )}
      <ol className="mt-6 space-y-4" aria-label="Progress">
        {TIMELINE.map((step, i) => {
          const done = current > i
          const now = current === i
          return (
            <li
              key={step.status}
              aria-current={now ? 'step' : undefined}
              className={cn('flex gap-3', !done && !now && 'opacity-50')}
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
                  {step.label}
                  {now && <span className="sr-only"> (now)</span>}
                </span>
                {now && <span className="text-sm text-dim">{step.note}</span>}
              </span>
            </li>
          )
        })}
      </ol>
    </main>
  )
}
