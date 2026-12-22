/** The replayed night along the bottom of the map: how busy it was, and how far it has got. */
import { Play, Square, X } from 'lucide-react'
import { useEffect, useId, useState, type KeyboardEvent, type PointerEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { Button } from '@/components/ui/button'
import type { ReplayStatus } from '@/lib/api/types'
import { useReplayUi } from './queries'

/** Simulated seconds after midnight as a 24-hour clock. */
export const clock = (seconds: number) =>
  [Math.floor(seconds / 3600), Math.floor((seconds % 3600) / 60)]
    .map((part) => String(part).padStart(2, '0'))
    .join(':')

const HEIGHT = 100

/** The area under the curve, in a box one unit wide per bucket. */
export function areaPath(counts: number[]): string {
  const peak = Math.max(1, ...counts)
  const points = counts.map((n, i) => `L${i + 0.5},${HEIGHT - (n / peak) * (HEIGHT - 4)}`)
  return `M0,${HEIGHT} ${points.join(' ')} L${counts.length},${HEIGHT} Z`
}

function Curve({ status }: { status: ReplayStatus }) {
  const { t } = useTranslation()
  const clip = useId()
  const [at, setAt] = useState<number | null>(null)
  const counts = status.curve ?? []
  const rain = status.rain ?? []
  if (counts.length === 0) return null

  const duration = status.duration_seconds ?? 1
  const width = duration / counts.length
  const head = Math.min(1, (status.sim_seconds ?? 0) / duration) * counts.length
  const busiest = counts.indexOf(Math.max(...counts))
  const detail = (i: number) =>
    t('replay.bucket', { time: clock(i * width), messages: counts[i], rain: rain[i] })

  const point = (event: PointerEvent<HTMLDivElement>) => {
    const box = event.currentTarget.getBoundingClientRect()
    const i = Math.floor(((event.clientX - box.left) / box.width) * counts.length)
    setAt(Math.max(0, Math.min(counts.length - 1, i)))
  }
  const step = (event: KeyboardEvent) => {
    const by = event.key === 'ArrowRight' ? 1 : event.key === 'ArrowLeft' ? -1 : 0
    if (!by) return
    event.preventDefault()
    setAt((i) => Math.max(0, Math.min(counts.length - 1, (i ?? Math.floor(head)) + by)))
  }

  return (
    <div className="min-w-0 flex-1">
      <div
        role="img"
        aria-label={t('replay.curveLabel', {
          time: clock(busiest * width),
          messages: counts[busiest],
        })}
        tabIndex={0}
        className="relative h-12 cursor-crosshair rounded focus-visible:outline-2 focus-visible:outline-accent"
        onPointerMove={point}
        onPointerLeave={() => setAt(null)}
        onBlur={() => setAt(null)}
        onKeyDown={step}
      >
        <svg
          aria-hidden
          viewBox={`0 0 ${counts.length} ${HEIGHT}`}
          preserveAspectRatio="none"
          className="size-full overflow-visible"
        >
          <clipPath id={clip}>
            <rect width={head} height={HEIGHT} />
          </clipPath>
          {/* What is still to come, faint, and what has happened. */}
          <path d={areaPath(counts)} fill="var(--series-1)" opacity={0.14} />
          <path
            d={areaPath(counts)}
            clipPath={`url(#${clip})`}
            fill="var(--series-1)"
            fillOpacity={0.35}
            stroke="var(--series-1)"
            strokeWidth={2}
            vectorEffect="non-scaling-stroke"
          />
          <line
            x1={head}
            x2={head}
            y2={HEIGHT}
            stroke="var(--text)"
            strokeWidth={2}
            vectorEffect="non-scaling-stroke"
          />
          {at !== null && (
            <line
              x1={at + 0.5}
              x2={at + 0.5}
              y2={HEIGHT}
              stroke="var(--text-dim)"
              vectorEffect="non-scaling-stroke"
            />
          )}
        </svg>
        {at !== null && (
          <p
            role="status"
            className="glass num pointer-events-none absolute bottom-full z-10 mb-1 -translate-x-1/2 px-2 py-1 text-xs whitespace-nowrap"
            style={{ left: `${Math.min(85, Math.max(15, ((at + 0.5) / counts.length) * 100))}%` }}
          >
            {detail(at)}
          </p>
        )}
      </div>
      <div aria-hidden className="num flex justify-between text-[10px] text-dim">
        {[0, 1, 2, 3, 4, 5, 6].map((hour) => (
          <span key={hour}>{clock((duration / 6) * hour)}</span>
        ))}
      </div>
    </div>
  )
}

interface Props {
  status: ReplayStatus | undefined
  onStop: () => void
  onAgain: () => void
  starting: boolean
}

export function ReplayBar({ status, onStop, onAgain, starting }: Props) {
  const { t } = useTranslation()
  const { watched, watch } = useReplayUi()
  const running = status?.state === 'running'
  const run = status?.run_id ?? null

  // A night already under way when the page opens is shown too.
  useEffect(() => {
    if (running && run) watch(run)
  }, [running, run, watch])

  if (!status || !run || watched !== run) return null
  const progress = Math.round(((status.sim_seconds ?? 0) / (status.duration_seconds || 1)) * 100)

  return (
    <section
      aria-label={t('replay.title')}
      data-testid="replay-bar"
      data-state={status.state}
      // The space below is for the map's credit line.
      className="glass mb-5 flex flex-wrap items-center gap-x-4 gap-y-2 p-3"
    >
      <div className="min-w-36">
        <p className="text-xs text-dim">
          {running ? t('replay.title') : t(`replay.state.${status.state}`)}
        </p>
        <p className="num text-2xl leading-tight font-semibold">{clock(status.sim_seconds ?? 0)}</p>
        <p className="num text-xs text-dim">
          {t('replay.sent', { sent: status.sent, total: status.count })}
        </p>
        <p className="num text-xs text-dim">
          {t('replay.outcomes', { claimed: status.claimed, resolved: status.resolved })}
        </p>
      </div>
      <div
        role="progressbar"
        aria-label={t('replay.title')}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={progress}
        className="sr-only"
      />
      <div className="order-last flex w-full sm:order-none sm:w-auto sm:flex-1">
        <Curve status={status} />
      </div>
      <div className="ml-auto flex gap-1">
        {running ? (
          <Button variant="outline" size="sm" onClick={onStop}>
            <Square aria-hidden className="size-3.5" /> {t('replay.stop')}
          </Button>
        ) : (
          <>
            <Button variant="outline" size="sm" onClick={onAgain} disabled={starting}>
              <Play aria-hidden className="size-3.5" /> {t('replay.again')}
            </Button>
            <Button
              variant="ghost"
              size="icon"
              onClick={() => watch(null)}
              aria-label={t('replay.dismiss')}
            >
              <X aria-hidden className="size-4" />
            </Button>
          </>
        )}
      </div>
    </section>
  )
}
