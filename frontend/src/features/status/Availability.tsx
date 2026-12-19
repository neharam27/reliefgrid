import { CircleAlert, CircleCheck, CircleX, Lock, type LucideIcon } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { cn } from '@/lib/cn'
import type { PublicStatus } from '@/lib/api/types'

export type Availability = PublicStatus['camps'][number]['availability']

const LOOK: Record<Availability, { icon: LucideIcon; style: string }> = {
  space_available: { icon: CircleCheck, style: 'border-low/50 text-low-ink' },
  nearly_full: { icon: CircleAlert, style: 'border-medium/60 text-medium-ink' },
  full: { icon: CircleX, style: 'border-critical/60 text-danger-ink' },
  closed: { icon: Lock, style: 'border-line text-dim' },
}

/** Icon, colour and words together, so it does not depend on colour. */
export function AvailabilityBadge({ value }: { value: Availability }) {
  const { t } = useTranslation()
  const { icon: Icon, style } = LOOK[value]
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-medium',
        style,
      )}
    >
      <Icon aria-hidden className="size-3.5" />
      {t(`status_page.availability.${value}`)}
    </span>
  )
}
