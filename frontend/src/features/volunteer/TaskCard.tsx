import { Users } from 'lucide-react'
import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import { NeedIcons, StatusPill, UrgencyBadge, VulnerableChips } from '@/components/urgency'
import type { HelpRequest } from '@/lib/api/types'
import { formatDistance } from '@/lib/format'
import { distanceTo, type Point } from '@/lib/geo'

export const titleOf = (task: HelpRequest) => task.summary_en || task.description

export function TaskCard({
  task,
  here,
  children,
}: {
  task: HelpRequest
  here: Point | null
  children?: ReactNode
}) {
  const { t } = useTranslation()
  const distance = distanceTo(here, task)
  return (
    <Link
      to={`/volunteer/tasks/${task.id}`}
      className="block rounded-panel border border-line bg-elev p-3 active:bg-accent/10"
      data-testid={`task-${task.id}`}
      data-status={task.status}
    >
      <div className="flex items-center gap-2">
        <UrgencyBadge urgency={task.urgency} />
        {task.status !== 'open' && <StatusPill status={task.status} />}
        {distance !== null && (
          <span className="num ml-auto text-sm font-semibold">{formatDistance(distance)}</span>
        )}
      </div>
      <p className="mt-1.5 line-clamp-2 font-medium">{titleOf(task)}</p>
      <p className="text-sm text-dim">{task.location_text || task.area}</p>
      <div className="mt-1.5 flex flex-wrap items-center gap-2">
        <NeedIcons needs={task.need_types} labelled />
        {task.people_count != null && (
          <span className="inline-flex items-center gap-1 text-xs text-dim">
            <Users aria-hidden className="size-3.5" />
            {task.people_count} <span className="sr-only">{t('task.people')}</span>
          </span>
        )}
        <VulnerableChips groups={task.vulnerable} />
      </div>
      {children}
    </Link>
  )
}
