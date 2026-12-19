import { useTranslation } from 'react-i18next'
import { cn } from '@/lib/cn'
import { NEEDS, STATUS_LABEL, URGENCY, VULNERABLE, type Status, type Urgency } from '@/lib/domain'

const URGENCY_STYLE: Record<Urgency, string> = {
  critical: 'bg-critical/15 text-critical-ink border-critical/50',
  high: 'bg-high/15 text-high-ink border-high/50',
  medium: 'bg-medium/15 text-medium-ink border-medium/50',
  low: 'bg-low/15 text-low-ink border-low/50',
}

const chip = 'inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-medium'

/** Colour, icon and word together: colour is never the only signal. */
export function UrgencyBadge({ urgency, className }: { urgency: Urgency; className?: string }) {
  useTranslation()
  const { icon: Icon, label } = URGENCY[urgency]
  return (
    <span className={cn(chip, URGENCY_STYLE[urgency], className)}>
      <Icon aria-hidden className="size-3" />
      {label}
    </span>
  )
}

const STATUS_STYLE: Record<Status, string> = {
  needs_review: 'border-medium/50 text-medium-ink',
  open: 'border-accent/60 text-accent',
  claimed: 'border-accent/40 text-ink',
  en_route: 'border-accent/40 text-ink',
  on_site: 'border-accent/40 text-ink',
  resolved: 'border-low/50 text-low-ink',
  unreachable: 'border-high/50 text-high-ink',
  rejected: 'border-line text-dim',
  merged: 'border-line text-dim',
}

export function StatusPill({ status }: { status: Status }) {
  useTranslation()
  return <span className={cn(chip, STATUS_STYLE[status])}>{STATUS_LABEL[status]}</span>
}

export function NeedIcons({ needs, labelled = false }: { needs: string[]; labelled?: boolean }) {
  useTranslation()
  return (
    <span className="inline-flex flex-wrap items-center gap-1.5 text-dim">
      {needs.map((need) => {
        const known = NEEDS[need]
        if (!known) return null
        const Icon = known.icon
        return (
          <span key={need} className="inline-flex items-center gap-1 text-xs" title={known.label}>
            <Icon aria-hidden className="size-3.5" />
            <span className={labelled ? undefined : 'sr-only'}>{known.label}</span>
          </span>
        )
      })}
    </span>
  )
}

export function VulnerableChips({ groups }: { groups: string[] }) {
  useTranslation()
  if (groups.length === 0) return null
  return (
    <span className="inline-flex flex-wrap gap-1">
      {groups.map((group) => (
        <span key={group} className={cn(chip, 'border-line text-dim')}>
          {VULNERABLE[group] ?? group}
        </span>
      ))}
    </span>
  )
}
