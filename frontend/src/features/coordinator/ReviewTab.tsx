import { Check, X } from 'lucide-react'
import { useMemo } from 'react'
import { EmptyState } from '@/components/feedback'
import { Button } from '@/components/ui/button'
import type { HelpRequest } from '@/lib/api/types'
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
        onSuccess: () =>
          notify(kind === 'approve' ? 'Approved: now open to volunteers.' : 'Rejected.'),
        onError: (error) => notify(error.message, 'error'),
      },
    )
}

export function ReviewTab({ board }: { board: HelpRequest[] }) {
  const queue = useMemo(() => reviewQueue(board), [board])
  const { selectedId, select, hover } = useDashboard()
  const act = useReviewActions()

  if (queue.length === 0) {
    return (
      <EmptyState title="Nothing waiting for review">
        New reports appear here as they arrive.
      </EmptyState>
    )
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
              Why: {request.review_reasons.map((key) => reviewReason(key).label).join(', ')}
            </p>
          )}
          <div className="flex gap-2 px-3 pb-2">
            <Button
              size="sm"
              onClick={() => act(request, 'approve')}
              aria-label={`Approve ${request.area ?? 'request'}`}
            >
              <Check aria-hidden className="size-4" />
              Approve
            </Button>
            <Button
              size="sm"
              variant="danger"
              onClick={() => act(request, 'reject')}
              aria-label={`Reject ${request.area ?? 'request'}`}
            >
              <X aria-hidden className="size-4" />
              Reject
            </Button>
          </div>
        </li>
      ))}
    </ul>
  )
}
