import { AnimatePresence, motion, useReducedMotion } from 'framer-motion'
import { Radio } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { TimeAgo } from '@/components/feedback'
import { UrgencyBadge } from '@/components/urgency'
import { NEEDS, VULNERABLE } from '@/lib/domain'
import i18n from '@/lib/i18n'
import { useDashboard, type TickerItem } from './state'

const WHAT = { new: 'ticker.new', claimed: 'ticker.claimed', status: 'ticker.update' } as const

export function describe(item: TickerItem): string {
  const { request } = item
  const needs = request.need_types.map((n) => NEEDS[n]?.label ?? n).join(', ')
  const groups = request.vulnerable.map((v) => VULNERABLE[v] ?? v).join(', ')
  const people = request.people_count
    ? i18n.t(groups ? 'ticker.peopleIncl' : 'ticker.people', {
        count: request.people_count,
        groups: groups.toLowerCase(),
      })
    : groups
  return [request.area ?? i18n.t('ticker.unknownPlace'), needs, people].filter(Boolean).join(' · ')
}

/** The newest events, as they happen. */
export function Ticker() {
  const { t } = useTranslation()
  const items = useDashboard((s) => s.ticker)
  const select = useDashboard((s) => s.select)
  const still = useReducedMotion()

  return (
    <section
      aria-label={t('ticker.title')}
      className="glass w-[min(26rem,calc(100%-1.5rem))] overflow-hidden"
    >
      <h2 className="flex items-center gap-1.5 border-b border-line px-3 py-1.5 text-xs font-medium text-dim">
        <Radio aria-hidden className="size-3.5" /> {t('ticker.title')}
      </h2>
      <ul
        className="max-h-44 overflow-y-auto"
        data-testid="ticker"
        // New lines are read out politely, never over what the person is doing.
        aria-live="polite"
        aria-relevant="additions"
      >
        {items.length === 0 && (
          <li className="px-3 py-2 text-xs text-dim">{t('ticker.waiting')}</li>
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
                <span className="w-14 shrink-0 font-medium">{t(WHAT[item.what])}</span>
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
