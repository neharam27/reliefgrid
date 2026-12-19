import { ChevronDown, ChevronUp } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router'
import { AttributionControl, type MapRef } from 'react-map-gl/maplibre'
import { MapMarker as Marker } from '@/components/map/MapMarker'
import { EmptyState } from '@/components/feedback'
import { MapView } from '@/components/map/MapView'
import { cn } from '@/lib/cn'
import { readMeta } from '@/lib/db'
import { URGENCY } from '@/lib/domain'
import { byPriority, pointOf } from '@/lib/geo'
import { HELD, setAvailability } from '../actions'
import { DownloadArea } from '../offline/DownloadArea'
import { usePosition } from '../offline/position'
import { useLive, useTasks } from '../offline/useLive'
import { TaskCard, titleOf } from '../TaskCard'
import { useVolunteer } from '../useVolunteer'

function Availability() {
  const { t } = useTranslation()
  const me = useLive(() => readMeta('me'), [])
  const [problem, setProblem] = useState('')
  const available = me?.is_available ?? false
  const toggle = async () => {
    setProblem('')
    try {
      await setAvailability(!available)
    } catch {
      setProblem(t('nearby.needsConnection'))
    }
  }
  return (
    <div className="flex items-center gap-2">
      {problem && (
        <span role="alert" className="text-xs text-danger-ink">
          {problem}
        </span>
      )}
      <button
        type="button"
        role="switch"
        aria-checked={available}
        disabled={!me}
        onClick={() => void toggle()}
        className="flex min-h-11 items-center gap-2 text-sm font-medium"
      >
        {available ? t('nearby.available') : t('nearby.offDuty')}
        <span
          aria-hidden
          className={cn(
            'flex h-6 w-11 items-center rounded-full p-0.5',
            available ? 'justify-end bg-accent' : 'justify-start bg-line',
          )}
        >
          <span className="size-5 rounded-full bg-white shadow" />
        </span>
      </button>
    </div>
  )
}

export function Component() {
  const { t } = useTranslation()
  const user = useVolunteer()
  const tasks = useTasks() ?? []
  const here = usePosition()
  const navigate = useNavigate()
  const map = useRef<MapRef>(null)
  const [tall, setTall] = useState(false)
  const [loaded, setLoaded] = useState(false)
  const centred = useRef(false)

  const mine = byPriority(
    tasks.filter((t) => t.claimed_by === user.id && HELD.includes(t.status)),
    here,
  )
  const open = byPriority(
    tasks.filter((t) => t.status === 'open'),
    here,
  )

  // Move to the volunteer once, then leave the map where they put it.
  useEffect(() => {
    if (!here || !loaded || centred.current) return
    centred.current = true
    // Centred in the half of the map that the list does not cover.
    const bottom = (map.current?.getContainer().clientHeight ?? 0) / 2
    map.current?.jumpTo({
      center: [here.lng, here.lat],
      zoom: 13,
      padding: { top: 0, left: 0, right: 0, bottom },
    })
  }, [here, loaded])

  return (
    <div className="relative h-full">
      <MapView
        ref={map}
        theme="field"
        onLoad={() => setLoaded(true)}
        // The list covers the bottom of the map, and the map's credit must stay visible.
        attributionControl={false}
      >
        <AttributionControl compact position="top-right" />
        {[...open, ...mine].map((task) => {
          const at = pointOf(task)
          if (!at) return null
          return (
            <Marker key={task.id} longitude={at.lng} latitude={at.lat}>
              <button
                type="button"
                aria-label={t('nearby.marker', {
                  urgency: URGENCY[task.urgency].label,
                  title: titleOf(task),
                })}
                onClick={() => void navigate(`/volunteer/tasks/${task.id}`)}
                className={cn(
                  'block size-5 rounded-full border-2 border-white shadow',
                  task.claimed_by === user.id && 'size-7 ring-2 ring-accent',
                )}
                style={{ background: URGENCY[task.urgency].color }}
              />
            </Marker>
          )
        })}
        {here && (
          <Marker longitude={here.lng} latitude={here.lat}>
            <span className="block size-4 rounded-full border-[3px] border-white bg-blue-600 shadow" />
          </Marker>
        )}
      </MapView>

      <section
        aria-label={t('nearby.tasks')}
        className={cn(
          'absolute inset-x-0 bottom-0 flex flex-col rounded-t-2xl border-t border-line bg-bg shadow-2xl',
          tall ? 'h-[88%]' : 'h-1/2',
        )}
      >
        <div className="flex items-center justify-between gap-2 px-4">
          <button
            type="button"
            onClick={() => setTall((value) => !value)}
            aria-expanded={tall}
            className="flex min-h-11 items-center gap-1 text-sm font-semibold"
          >
            {tall ? (
              <ChevronDown aria-hidden className="size-4" />
            ) : (
              <ChevronUp aria-hidden className="size-4" />
            )}
            {t('nearby.openNearby', { count: open.length })}
          </button>
          <Availability />
        </div>
        <div className="min-h-0 flex-1 space-y-2 overflow-y-auto px-3 pb-3">
          {mine.length > 0 && (
            <>
              <h2 className="text-xs font-medium text-dim">
                {t('nearby.yourTasks', { count: mine.length })}
              </h2>
              {mine.map((task) => (
                <TaskCard key={task.id} task={task} here={here} />
              ))}
              <h2 className="pt-1 text-xs font-medium text-dim">{t('nearby.openHeading')}</h2>
            </>
          )}
          {open.map((task) => (
            <TaskCard key={task.id} task={task} here={here} />
          ))}
          {open.length === 0 && (
            <EmptyState title={t('nearby.none')}>
              {here ? t('nearby.noneWithLocation') : t('nearby.noneNoLocation')}
            </EmptyState>
          )}
          <DownloadArea here={here} />
        </div>
      </section>
    </div>
  )
}
