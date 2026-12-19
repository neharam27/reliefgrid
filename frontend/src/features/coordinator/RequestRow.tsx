import { Users } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { TimeAgo } from '@/components/feedback'
import { NeedIcons, StatusPill, UrgencyBadge, VulnerableChips } from '@/components/urgency'
import { cn } from '@/lib/cn'
import type { HelpRequest } from '@/lib/api/types'

/** One request as a line of a list. */
export function RequestRow({
  request,
  selected,
  onSelect,
  onHover,
}: {
  request: HelpRequest
  selected?: boolean
  onSelect: (id: string) => void
  onHover?: (id: string | null) => void
}) {
  const { t } = useTranslation()
  return (
    <button
      data-testid="request-row"
      data-request-id={request.id}
      onClick={() => onSelect(request.id)}
      onMouseEnter={() => onHover?.(request.id)}
      onMouseLeave={() => onHover?.(null)}
      onFocus={() => onHover?.(request.id)}
      onBlur={() => onHover?.(null)}
      aria-pressed={selected}
      className={cn(
        'block w-full rounded-control border border-transparent px-3 py-2 text-left hover:bg-accent/10',
        selected && 'border-accent bg-accent/10',
      )}
    >
      <span className="flex items-center justify-between gap-2">
        <UrgencyBadge urgency={request.urgency} />
        <TimeAgo value={request.created_at} className="text-xs text-dim" />
      </span>
      <span className="mt-1 flex items-center gap-2 text-sm font-medium">
        {request.area ?? t('ticker.unknownPlace')}
        {request.people_count != null && (
          <span className="inline-flex items-center gap-1 text-xs font-normal text-dim">
            <Users aria-hidden className="size-3" />
            {request.people_count}
          </span>
        )}
      </span>
      <span className="mt-0.5 line-clamp-2 text-xs text-dim">
        {request.summary_en ?? request.description}
      </span>
      <span className="mt-1.5 flex flex-wrap items-center gap-2">
        <StatusPill status={request.status} />
        <NeedIcons needs={request.need_types} />
        <VulnerableChips groups={request.vulnerable} />
      </span>
    </button>
  )
}
