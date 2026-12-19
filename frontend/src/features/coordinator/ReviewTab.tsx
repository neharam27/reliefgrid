import { Check, X } from 'lucide-react'
import { useMemo } from 'react'
import { useTranslation } from 'react-i18next'
import { EmptyState } from '@/components/feedback'
import { Button } from '@/components/ui/button'
import type { HelpRequest } from '@/lib/api/types'
import i18n from '@/lib/i18n'
import { reviewOrder } from './board'
import { notify } from './toast'
import { reviewReason } from './evidence'
import { RequestRow } from './RequestRow'
import { useDecision } from './queries'
import { useDashboard } from './state'

export const reviewQueue = (board: HelpRequest[]) =>
  board.filter((r) => r.status === 'needs_review').sort(reviewOrder)

/** Approve or reject, and say so; refusals (such as no location yet) are shown to the user. */
export function useReviewActions() {
  const decide = useDecision()
  return (request: HelpRequest, kind: 'approve' | 'reject') =>
    decide.mutate(
      { kind, id: request.id, version: request.version },
      {
        onSuccess: () => notify(i18n.t(kind === 'approve' ? 'review.approved' : 'review.rejected')),
        onError: (error) => notify(error.message, 'error'),
      },
    )
}

export function ReviewTab({ board }: { board: HelpRequest[] }) {
  const { t } = useTranslation()
  const queue = useMemo(() => reviewQueue(board), [board])
  const { selectedId, select, hover } = useDashboard()
  const act = useReviewActions()

  if (queue.length === 0) {
    return <EmptyState title={t('review.none')}>{t('review.noneHint')}</EmptyState>
  }
  return (
    <ul className="h-full space-y-1 overflow-y-auto p-2" data-testid="review-queue">
      {queue.map((request) => (
        <li key={request.id} className="rounded-control border border-line">
          <RequestRow
            request={request}
            selected={request.id === selectedId}
            onSelect={select}
            onHover={hover}
          />
          {request.review_reasons.length > 0 && (
            <p className="px-3 pb-1 text-xs text-dim">
              {t('review.why', {
                reasons: request.review_reasons.map((key) => reviewReason(key).label).join(', '),
              })}
            </p>
          )}
          <div className="flex gap-2 px-3 pb-2">
            <Button
              size="sm"
              onClick={() => act(request, 'approve')}
              aria-label={t('review.approveFor', { place: request.area ?? t('review.request') })}
            >
              <Check aria-hidden className="size-4" />
              {t('review.approve')}
            </Button>
            <Button
              size="sm"
              variant="danger"
              onClick={() => act(request, 'reject')}
              aria-label={t('review.rejectFor', { place: request.area ?? t('review.request') })}
            >
              <X aria-hidden className="size-4" />
              {t('review.reject')}
            </Button>
          </div>
        </li>
      ))}
    </ul>
  )
}
