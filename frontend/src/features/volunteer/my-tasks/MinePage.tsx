import { useTranslation } from 'react-i18next'
import { EmptyState } from '@/components/feedback'
import { LanguageToggle } from '@/components/LanguageToggle'
import { Button } from '@/components/ui/button'
import type { HelpRequest } from '@/lib/api/types'
import type { OutboxItem } from '@/lib/db'
import { byPriority } from '@/lib/geo'
import { HELD, leave } from '../actions'
import { usePosition } from '../offline/position'
import { useOutbox, useTasks } from '../offline/useLive'
import { TaskCard } from '../TaskCard'
import { useVolunteer } from '../useVolunteer'

/** The translation key for a task's sync state, and its colour. */
function syncLine(changes: OutboxItem[]): [string, number, string] {
  const waiting = changes.filter((c) => c.state === 'pending' || c.state === 'sending').length
  if (waiting) return ['mine.waitingToSync', waiting, 'text-medium-ink']
  if (changes.some((c) => c.state === 'rejected')) return ['mine.notApplied', 0, 'text-danger-ink']
  return ['sync.synced', 0, 'text-low-ink']
}

export function Component() {
  const { t } = useTranslation()
  const user = useVolunteer()
  const tasks = useTasks() ?? []
  const changes = useOutbox() ?? []
  const here = usePosition()

  const mine = tasks.filter((task) => task.claimed_by === user.id)
  const active = byPriority(
    mine.filter((task) => HELD.includes(task.status)),
    here,
  )
  const past = mine
    .filter((task) => !HELD.includes(task.status))
    .sort((a, b) => b.updated_at.localeCompare(a.updated_at))

  const card = (task: HelpRequest) => {
    const [text, count, tone] = syncLine(changes.filter((c) => c.request_id === task.id))
    return (
      <TaskCard key={task.id} task={task} here={here}>
        <p className={`mt-1.5 text-xs font-medium ${tone}`} data-testid="sync-state">
          {t(text, { count })}
        </p>
      </TaskCard>
    )
  }

  return (
    <div className="h-full space-y-2 overflow-y-auto p-3">
      <h1 className="text-lg font-semibold">{t('volunteer.myTasks')}</h1>
      <h2 className="text-xs font-medium text-dim">{t('mine.active')}</h2>
      {active.map(card)}
      {active.length === 0 && <EmptyState title={t('mine.none')} />}
      {past.length > 0 && (
        <>
          <h2 className="pt-2 text-xs font-medium text-dim">{t('mine.past')}</h2>
          {past.map(card)}
        </>
      )}
      <div className="pt-4">
        <p className="pb-2 text-sm text-dim">{t('mine.signedInAs', { name: user.name })}</p>
        <LanguageToggle className="mb-3" />
        <Button variant="outline" size="lg" className="w-full" onClick={() => void leave()}>
          {t('common.signOut')}
        </Button>
      </div>
    </div>
  )
}
