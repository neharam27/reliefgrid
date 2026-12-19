/** The public status page: how many people are waiting, and where camps have room. */
import { useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import { useTheme } from '@/app/theme'
import { ErrorState, Loading, TimeAgo } from '@/components/feedback'
import { LanguageToggle } from '@/components/LanguageToggle'
import { Button } from '@/components/ui/button'
import { formatNumber } from '@/lib/format'
import { AreaMap } from './AreaMap'
import { AvailabilityBadge, type Availability } from './Availability'
import { usePublicStatus } from './queries'

const ORDER: Record<Availability, number> = {
  space_available: 0,
  nearly_full: 1,
  full: 2,
  closed: 3,
}

function Tile({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-panel border border-line p-3">
      <dt className="text-xs text-dim">{label}</dt>
      <dd className="num mt-1 text-3xl font-semibold">{formatNumber(value)}</dd>
    </div>
  )
}

export function Component() {
  const { t } = useTranslation()
  useTheme('field')
  const status = usePublicStatus()
  const [onlySpace, setOnlySpace] = useState(false)

  return (
    <div className="mx-auto max-w-3xl px-4 pb-12">
      <header className="flex items-center justify-between gap-3 py-3">
        <Link to="/" className="font-semibold">
          ReliefGrid
        </Link>
        <LanguageToggle />
      </header>
      <main>
        <h1 className="text-2xl font-semibold">{t('status_page.title')}</h1>
        {status.isPending ? (
          <Loading />
        ) : status.isError ? (
          <ErrorState message={status.error.message} onRetry={() => void status.refetch()} />
        ) : (
          <StatusBody
            data={status.data}
            onlySpace={onlySpace}
            onOnlySpace={setOnlySpace}
            updated={<TimeAgo value={status.data.updated_at} />}
          />
        )}
        <p className="mt-8 text-sm text-dim">{t('status_page.privacy')}</p>
        <div className="mt-4 flex flex-wrap gap-3">
          <Button asChild>
            <Link to="/report">{t('landing.needHelp')}</Link>
          </Button>
          <Button asChild variant="outline">
            <Link to="/login">{t('common.signIn')}</Link>
          </Button>
        </div>
      </main>
    </div>
  )
}

function StatusBody({
  data,
  onlySpace,
  onOnlySpace,
  updated,
}: {
  data: NonNullable<ReturnType<typeof usePublicStatus>['data']>
  onlySpace: boolean
  onOnlySpace: (value: boolean) => void
  updated: ReactNode
}) {
  const { t } = useTranslation()
  const { totals } = data
  const most = Math.max(1, ...data.areas.map((a) => a.waiting + a.being_helped))
  const camps = data.camps
    .filter(
      (c) => !onlySpace || c.availability === 'space_available' || c.availability === 'nearly_full',
    )
    .sort((a, b) => ORDER[a.availability] - ORDER[b.availability] || a.camp.localeCompare(b.camp))

  return (
    <>
      <p className="mt-1 text-sm text-dim">
        {t('status_page.updatedLabel')} {updated}
      </p>
      <dl className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Tile label={t('status_page.waiting')} value={totals.waiting} />
        <Tile label={t('status_page.beingHelped')} value={totals.being_helped} />
        <Tile label={t('status_page.resolved')} value={totals.resolved} />
        <Tile label={t('status_page.campsWithSpace')} value={totals.camps_with_space} />
      </dl>

      <section aria-labelledby="areas-heading" className="mt-8">
        <h2 id="areas-heading" className="text-lg font-semibold">
          {t('status_page.areasTitle')}
        </h2>
        <div
          role="region"
          aria-label={t('status_page.mapLabel')}
          className="mt-3 h-72 overflow-hidden rounded-panel border border-line"
        >
          <AreaMap areas={data.areas} theme="field" />
        </div>
        <p className="mt-1 text-xs text-dim">{t('status_page.mapNote')}</p>
        {data.areas.length === 0 ? (
          <p className="mt-3 text-sm">{t('status_page.noRequests')}</p>
        ) : (
          <table className="mt-3 w-full text-sm">
            <caption className="sr-only">{t('status_page.areasTitle')}</caption>
            <thead>
              <tr className="text-left text-xs text-dim">
                <th scope="col" className="py-1 font-medium">
                  {t('status_page.area')}
                </th>
                <th scope="col" className="py-1 text-right font-medium">
                  {t('status_page.waiting')}
                </th>
                <th scope="col" className="py-1 text-right font-medium">
                  {t('status_page.beingHelped')}
                </th>
              </tr>
            </thead>
            <tbody>
              {data.areas.map((area) => (
                <tr key={area.area ?? 'other'} className="border-t border-line">
                  <th scope="row" className="py-2 text-left font-normal">
                    <span>{area.area ?? t('status_page.otherAreas')}</span>
                    <span
                      aria-hidden
                      className="mt-1 block h-1.5 rounded-full bg-accent/70"
                      style={{ width: `${((area.waiting + area.being_helped) / most) * 100}%` }}
                    />
                  </th>
                  <td className="num py-2 text-right">{formatNumber(area.waiting)}</td>
                  <td className="num py-2 text-right">{formatNumber(area.being_helped)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <section aria-labelledby="camps-heading" className="mt-8">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 id="camps-heading" className="text-lg font-semibold">
            {t('status_page.campsTitle')}
          </h2>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={onlySpace}
              onChange={(event) => onOnlySpace(event.target.checked)}
              className="size-4"
            />
            {t('status_page.onlySpace')}
          </label>
        </div>
        {camps.length === 0 ? (
          <p className="mt-3 text-sm">{t('status_page.noCamps')}</p>
        ) : (
          <ul className="mt-3 divide-y divide-line rounded-panel border border-line">
            {camps.map((camp) => (
              <li
                key={camp.camp}
                data-testid="camp-row"
                className="flex items-center justify-between gap-3 px-3 py-2"
              >
                <span>
                  <span className="block text-sm font-medium">{camp.camp}</span>
                  {camp.area && <span className="block text-xs text-dim">{camp.area}</span>}
                </span>
                <AvailabilityBadge value={camp.availability} />
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  )
}
