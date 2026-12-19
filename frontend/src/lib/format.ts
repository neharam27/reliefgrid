import i18n, { currentLocale } from './i18n'

const CHENNAI = 'Asia/Kolkata'

const clocks = new Map<string, Intl.DateTimeFormat>()

export function formatDateTime(value: string | Date): string {
  const locale = currentLocale()
  let clock = clocks.get(locale)
  if (!clock) {
    clock = new Intl.DateTimeFormat(locale, {
      timeZone: CHENNAI,
      day: 'numeric',
      month: 'short',
      hour: '2-digit',
      minute: '2-digit',
    })
    clocks.set(locale, clock)
  }
  return clock.format(new Date(value))
}

export const formatNumber = (value: number, options?: Intl.NumberFormatOptions) =>
  new Intl.NumberFormat(currentLocale(), options).format(value)

/** "12s ago", "5m ago", "3h ago", "2d ago". A clock slightly ahead of ours reads as now. */
export function timeAgo(value: string | Date, now: number = Date.now()): string {
  const seconds = Math.max(0, Math.floor((now - new Date(value).getTime()) / 1000))
  if (seconds < 5) return i18n.t('time.justNow')
  if (seconds < 60) return i18n.t('time.secondsAgo', { n: seconds })
  if (seconds < 3600) return i18n.t('time.minutesAgo', { n: Math.floor(seconds / 60) })
  if (seconds < 86400) return i18n.t('time.hoursAgo', { n: Math.floor(seconds / 3600) })
  return i18n.t('time.daysAgo', { n: Math.floor(seconds / 86400) })
}

export function formatDuration(seconds: number | null | undefined): string {
  if (seconds == null) return '–'
  if (seconds < 60) return i18n.t('time.seconds', { n: Math.round(seconds) })
  if (seconds < 3600) return i18n.t('time.minutes', { n: Math.round(seconds / 60) })
  return i18n.t('time.hours', {
    n: formatNumber(seconds / 3600, { maximumFractionDigits: 1, minimumFractionDigits: 1 }),
  })
}

export const formatDistance = (metres: number) =>
  metres < 950
    ? i18n.t('unit.metres', { n: Math.round(metres / 10) * 10 })
    : i18n.t('unit.kilometres', {
        n: formatNumber(metres / 1000, { maximumFractionDigits: 1, minimumFractionDigits: 1 }),
      })
