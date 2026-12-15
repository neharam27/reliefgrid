import { AnimatePresence, motion, useReducedMotion } from 'framer-motion'
import { Radio } from 'lucide-react'
import { TimeAgo } from '@/components/feedback'
import { UrgencyBadge } from '@/components/urgency'
import { NEEDS } from '@/lib/domain'
import { useDashboard, type TickerItem } from './state'

const WHAT = { new: 'New', claimed: 'Claimed', status: 'Update' } as const

export function describe(item: TickerItem): string {
  const { request } = item
  const needs = request.need_types.map((n) => NEEDS[n]?.label ?? n).join(', ')
  const people = request.people_count
    ? `${request.people_count} ${request.people_count === 1 ? 'person' : 'people'}${
        request.vulnerable.length ? ` incl. ${request.vulnerable.join(', ')}` : ''
      }`
    : request.vulnerable.join(', ')
  return [request.area ?? 'Location unknown', needs, people].filter(Boolean).join(' · ')
}

/** The newest events, as they happen. */
export function Ticker() {
  const items = useDashboard((s) => s.ticker)
  const select = useDashboard((s) => s.select)
  const still = useReducedMotion()

  return (
    <section
      aria-label="Live activity"
      className="glass w-[min(26rem,calc(100%-1.5rem))] overflow-hidden"
    >
      <h2 className="flex items-center gap-1.5 border-b border-line px-3 py-1.5 text-xs font-medium text-dim">
        <Radio aria-hidden className="size-3.5" /> Live activity
      </h2>
      <ul className="max-h-44 overflow-y-auto" data-testid="ticker">
        {items.length === 0 && (
          <li className="px-3 py-2 text-xs text-dim">Waiting for activity…</li>
        )}
        <AnimatePresence initial={false}>
          {items.map((item) => (
            <motion.li
              key={item.key}
              layout={!still}
              initial={still ? false : { opacity: 0, height: 0 }}
              animate={{ opacity: 1, height: 'auto' }}
              transition={{ duration: 0.2, ease: 'easeOut' }}
              data-testid="ticker-item"
              data-request-id={item.request.id}
            >
              <button
                onClick={() => select(item.request.id)}
                className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-xs hover:bg-accent/10"
              >
                <span className="w-14 shrink-0 font-medium">{WHAT[item.what]}</span>
                <UrgencyBadge urgency={item.request.urgency} />
                <span className="min-w-0 flex-1 truncate">{describe(item)}</span>
                <TimeAgo value={item.at} className="shrink-0 text-dim" />
              </button>
            </motion.li>
          ))}
        </AnimatePresence>
      </ul>
    </section>
  )
}
