import { EmptyState } from '@/components/feedback'
import { Button } from '@/components/ui/button'
import type { HelpRequest } from '@/lib/api/types'
import type { OutboxItem } from '@/lib/db'
import { byPriority } from '@/lib/geo'
import { HELD, leave } from '../actions'
import { usePosition } from '../offline/position'
import { useOutbox, useTasks } from '../offline/useLive'
import { TaskCard } from '../TaskCard'
import { useVolunteer } from '../useVolunteer'

function syncLine(changes: OutboxItem[]): [string, string] {
  const waiting = changes.filter((c) => c.state === 'pending' || c.state === 'sending').length
  if (waiting) return [`${waiting} waiting to sync`, 'text-medium-ink']
  if (changes.some((c) => c.state === 'rejected')) return ['Not applied', 'text-danger-ink']
  return ['Synced', 'text-low-ink']
}

export function Component() {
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
    const [text, tone] = syncLine(changes.filter((c) => c.request_id === task.id))
    return (
      <TaskCard key={task.id} task={task} here={here}>
        <p className={`mt-1.5 text-xs font-medium ${tone}`} data-testid="sync-state">
          {text}
        </p>
      </TaskCard>
    )
  }

  return (
    <div className="h-full space-y-2 overflow-y-auto p-3">
      <h1 className="text-lg font-semibold">My tasks</h1>
      <h2 className="text-xs font-medium text-dim">Active</h2>
      {active.map(card)}
      {active.length === 0 && <EmptyState title="No task in hand" />}
      {past.length > 0 && (
        <>
          <h2 className="pt-2 text-xs font-medium text-dim">Past 7 days</h2>
          {past.map(card)}
        </>
      )}
      <div className="pt-4">
        <p className="pb-2 text-sm text-dim">Signed in as {user.name}</p>
        <Button variant="outline" size="lg" className="w-full" onClick={() => void leave()}>
          Sign out
        </Button>
      </div>
    </div>
  )
}
