import { ArrowLeft, Camera, Navigation, Phone } from 'lucide-react'
import { useState, type ChangeEvent } from 'react'
import { Link, useParams } from 'react-router'
import { EmptyState, Loading, useOnline } from '@/components/feedback'
import { Button } from '@/components/ui/button'
import { NeedIcons, StatusPill, UrgencyBadge, VulnerableChips } from '@/components/urgency'
import { db, type OutboxItem } from '@/lib/db'
import { STATUS_LABEL, WATER_LEVEL, type Status } from '@/lib/domain'
import { formatDateTime, formatDistance } from '@/lib/format'
import { distanceTo, pointOf } from '@/lib/geo'
import { compressPhoto } from '@/lib/photo'
import { claim, HELD, record } from '../actions'
import { usePosition } from '../offline/position'
import { useLive } from '../offline/useLive'
import { titleOf } from '../TaskCard'
import { CampCard } from './CampCard'
import { SlideToAdvance } from './SlideToAdvance'
import { useVolunteer } from '../useVolunteer'

const NEXT: Partial<Record<Status, Status>> = {
  claimed: 'en_route',
  en_route: 'on_site',
  on_site: 'resolved',
}

const SYNC_STATE: Record<OutboxItem['state'], string> = {
  pending: 'Waiting to sync',
  sending: 'Sending',
  applied: 'Synced',
  duplicate: 'Synced',
  rejected: 'Not applied',
}

export function Component() {
  const { id = '' } = useParams()
  // A different task starts with an empty note and no photo.
  return <TaskDetail key={id} id={id} />
}

function TaskDetail({ id }: { id: string }) {
  const user = useVolunteer()
  const here = usePosition()
  const online = useOnline()
  // null means looked up and absent; undefined means still looking.
  const task = useLive(async () => (await db.tasks.get(id)) ?? null, [id])
  const changes = useLive(
    () => db.outbox.where('request_id').equals(id).sortBy('client_time'),
    [id],
  )
  const [note, setNote] = useState('')
  const [photo, setPhoto] = useState<Blob | null>(null)
  const [problem, setProblem] = useState('')
  const [claiming, setClaiming] = useState(false)

  if (task === undefined) return <Loading />
  if (task === null) {
    return (
      <EmptyState title="This task is not on your phone">
        {/* Claiming can fail because someone else got there, which also removes the task. */}
        {problem && <span className="block text-danger-ink">{problem}</span>}
        <Link className="text-accent underline" to="/volunteer">
          Back to nearby tasks
        </Link>
      </EmptyState>
    )
  }

  const mine = task.claimed_by === user.id && HELD.includes(task.status)
  const next = mine ? NEXT[task.status] : undefined
  const distance = distanceTo(here, task)
  const at = pointOf(task)

  const save = async (newStatus?: Status) => {
    setProblem('')
    try {
      await record({ task, newStatus, note, photo: photo ?? undefined })
      setNote('')
      setPhoto(null)
    } catch {
      setProblem('Could not save this on your phone. Free some space and try again.')
    }
  }

  const take = async () => {
    setProblem('')
    setClaiming(true)
    try {
      await claim(task)
    } catch (error) {
      setProblem(error instanceof Error ? error.message : 'Could not claim this task.')
    } finally {
      setClaiming(false)
    }
  }

  const attach = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    setProblem('')
    try {
      setPhoto(await compressPhoto(file))
    } catch {
      setProblem('This photo could not be read.')
    }
  }

  return (
    <div className="h-full space-y-3 overflow-y-auto p-4">
      <Link to="/volunteer" className="inline-flex min-h-11 items-center gap-1 text-sm text-accent">
        <ArrowLeft aria-hidden className="size-4" />
        Nearby
      </Link>

      <div className="flex items-center gap-2">
        <UrgencyBadge urgency={task.urgency} />
        <span data-testid="task-status">
          <StatusPill status={task.status} />
        </span>
        {distance !== null && (
          <span className="num ml-auto text-sm font-semibold">{formatDistance(distance)}</span>
        )}
      </div>
      <h1 className="text-lg font-semibold">{titleOf(task)}</h1>
      {task.summary_en && task.summary_en !== task.description && (
        <p className="text-sm text-dim">“{task.description}”</p>
      )}

      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
        <dt className="text-dim">Where</dt>
        <dd>{task.location_text || task.area || 'Not said'}</dd>
        {task.people_count != null && (
          <>
            <dt className="text-dim">People</dt>
            <dd>{task.people_count}</dd>
          </>
        )}
        {task.water_level && (
          <>
            <dt className="text-dim">Water</dt>
            <dd>{WATER_LEVEL[task.water_level] ?? task.water_level}</dd>
          </>
        )}
      </dl>
      <div className="flex flex-wrap items-center gap-2">
        <NeedIcons needs={task.need_types} labelled />
        <VulnerableChips groups={task.vulnerable} />
      </div>

      <div className="grid grid-cols-2 gap-2">
        {task.contact_phone && (
          <Button asChild variant="outline" size="lg">
            <a href={`tel:${task.contact_phone}`}>
              <Phone aria-hidden className="size-5" />
              Call
            </a>
          </Button>
        )}
        {at && (
          <Button asChild variant="outline" size="lg">
            <a href={`geo:${at.lat},${at.lng}?q=${at.lat},${at.lng}`}>
              <Navigation aria-hidden className="size-5" />
              Directions
            </a>
          </Button>
        )}
      </div>

      {problem && (
        <p role="alert" className="text-sm text-danger-ink">
          {problem}
        </p>
      )}

      {task.status === 'open' && (
        <>
          <Button
            size="lg"
            className="h-16 w-full text-lg"
            disabled={!online || claiming}
            onClick={() => void take()}
          >
            Claim this task
          </Button>
          {!online && <p className="text-sm text-dim">Claiming needs a connection.</p>}
        </>
      )}

      {next && (
        <SlideToAdvance
          key={next}
          label={`Slide to mark ${STATUS_LABEL[next]}`}
          onDone={() => void save(next)}
        />
      )}

      {mine && (
        <section aria-label="Note and photo" className="space-y-2">
          <label className="block text-sm font-medium" htmlFor="note">
            Note for the control room
          </label>
          <textarea
            id="note"
            rows={3}
            maxLength={1000}
            value={note}
            onChange={(event) => setNote(event.target.value)}
            className="w-full rounded-control border border-line bg-elev p-3 text-base"
          />
          <div className="flex flex-wrap items-center gap-2">
            <label className="inline-flex h-12 cursor-pointer items-center gap-2 rounded-control border border-line px-4 font-medium focus-within:outline-2 focus-within:outline-accent">
              <Camera aria-hidden className="size-5" />
              {photo ? 'Change photo' : 'Add photo'}
              <input
                type="file"
                accept="image/*"
                capture="environment"
                className="sr-only"
                onChange={(event) => void attach(event)}
              />
            </label>
            {photo && (
              <span className="num text-sm text-dim">{Math.ceil(photo.size / 1000)} KB</span>
            )}
            <Button
              size="lg"
              className="ml-auto"
              disabled={!note.trim() && !photo}
              onClick={() => void save()}
            >
              Save note
            </Button>
          </div>
        </section>
      )}

      {mine && (
        <div className="grid grid-cols-2 gap-2">
          {task.status !== 'claimed' && (
            <Button
              variant="danger"
              size="lg"
              onClick={() =>
                window.confirm('Mark these people as unreachable?') && void save('unreachable')
              }
            >
              Can’t reach them
            </Button>
          )}
          {task.status !== 'on_site' && (
            <Button
              variant="outline"
              size="lg"
              onClick={() =>
                window.confirm('Give this task back for someone else?') && void save('open')
              }
            >
              Release task
            </Button>
          )}
        </div>
      )}

      <CampCard from={at ?? here} />

      {changes && changes.length > 0 && (
        <section aria-label="Your updates">
          <h2 className="mb-1 text-xs font-medium text-dim">Your updates</h2>
          <ol className="space-y-1 border-l border-line pl-3 text-sm">
            {changes.map((change) => (
              <li key={change.id} data-testid="my-update">
                <span className="font-medium">
                  {change.note_only ? 'Note' : STATUS_LABEL[change.new_status]}
                </span>
                {change.note && ` · ${change.note}`}
                <span className="text-dim">
                  {' '}
                  · {formatDateTime(change.client_time)} · {SYNC_STATE[change.state]}
                </span>
              </li>
            ))}
          </ol>
        </section>
      )}
    </div>
  )
}
