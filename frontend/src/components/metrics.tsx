import { animate, useReducedMotion } from 'framer-motion'
import { useEffect, useRef } from 'react'
import { useTranslation } from 'react-i18next'
import { cn } from '@/lib/cn'
import { formatNumber } from '@/lib/format'

/** Below this an extraction is not trusted; above the second it is. */
export const CONFIDENCE_LOW = 0.6
export const CONFIDENCE_HIGH = 0.8

export function ConfidenceBar({ label, value }: { label: string; value: number | null }) {
  const { t } = useTranslation()
  const level =
    value == null
      ? 'none'
      : value < CONFIDENCE_LOW
        ? 'low'
        : value < CONFIDENCE_HIGH
          ? 'fair'
          : 'good'
  const fill = { none: '', low: 'bg-critical', fair: 'bg-medium', good: 'bg-low' }[level]
  const percent = value == null ? 0 : Math.round(value * 100)
  return (
    <div className="space-y-1" data-level={level}>
      <div className="flex justify-between text-xs">
        <span className="text-dim">{label}</span>
        <span className="num">{value == null ? t('metrics.notAssessed') : `${percent}%`}</span>
      </div>
      <div
        role="meter"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
        className="h-1.5 overflow-hidden rounded-full bg-line"
      >
        <div className={cn('h-full rounded-full', fill)} style={{ width: `${percent}%` }} />
      </div>
    </div>
  )
}

/** Counts from the old value to the new one, so a change catches the eye. */
function CountUp({ value, format }: { value: number; format: (n: number) => string }) {
  const node = useRef<HTMLSpanElement>(null)
  const previous = useRef(0)
  const still = useReducedMotion()

  useEffect(() => {
    const element = node.current
    if (!element) return
    const from = previous.current
    previous.current = value
    if (still) {
      element.textContent = format(value)
      return
    }
    const controls = animate(from, value, {
      duration: 0.6,
      ease: 'easeOut',
      onUpdate: (current) => (element.textContent = format(current)),
    })
    return () => controls.stop()
  }, [value, format, still])

  return <span ref={node}>{format(value)}</span>
}

export function Sparkline({ points, label }: { points: number[]; label: string }) {
  if (points.length < 2) return null
  const max = Math.max(1, ...points)
  const step = 100 / (points.length - 1)
  const line = points.map((p, i) => `${(i * step).toFixed(1)},${(22 - (p / max) * 20).toFixed(1)}`)
  return (
    <svg
      viewBox="0 0 100 24"
      preserveAspectRatio="none"
      className="h-6 w-full"
      role="img"
      aria-label={label}
    >
      <polyline
        points={line.join(' ')}
        fill="none"
        stroke="var(--accent)"
        strokeWidth="1.5"
        vectorEffect="non-scaling-stroke"
      />
    </svg>
  )
}

const whole = (n: number) => formatNumber(Math.round(n))

export function KpiCard({
  label,
  value,
  format = whole,
  trend,
  hint,
}: {
  label: string
  value: number | null
  format?: (n: number) => string
  trend?: number[]
  hint?: string
}) {
  const { t } = useTranslation()
  return (
    <div className="glass flex min-w-24 flex-1 flex-col px-2.5 py-1.5" title={hint}>
      <p className="text-[11px] leading-tight tracking-wide text-dim uppercase">{label}</p>
      <p className="num mt-auto text-xl leading-tight font-semibold">
        {value == null ? '–' : <CountUp value={value} format={format} />}
      </p>
      {trend && <Sparkline points={trend} label={t('metrics.recentTrend', { label })} />}
    </div>
  )
}
