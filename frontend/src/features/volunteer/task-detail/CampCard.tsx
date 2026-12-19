import { Tent } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { readMeta } from '@/lib/db'
import { formatDistance } from '@/lib/format'
import { distanceMetres, type Point } from '@/lib/geo'
import { useLive } from '../offline/useLive'

/** Where to take people from here. Uses the list saved on the phone, so it works offline. */
export function CampCard({ from }: { from: Point | null }) {
  const { t } = useTranslation()
  const camps = useLive(() => readMeta('camps'), [])
  if (!from || !camps) return null
  const [nearest] = camps
    .filter((camp) => camp.is_open && camp.free > 0)
    .map((camp) => ({ camp, metres: distanceMetres(from, camp) }))
    .sort((a, b) => a.metres - b.metres)

  return (
    <section aria-label={t('camp.nearest')} className="rounded-panel border border-line p-3">
      <h2 className="flex items-center gap-1.5 text-xs font-medium text-dim">
        <Tent aria-hidden className="size-3.5" />
        {t('camp.nearest')}
      </h2>
      {nearest ? (
        <>
          <p className="mt-1 font-medium">{nearest.camp.name}</p>
          <p className="text-sm text-dim">{nearest.camp.address || nearest.camp.area}</p>
          <p className="num text-sm">
            {formatDistance(nearest.metres)} ·{' '}
            {t('camp.free', { count: nearest.camp.free, free: nearest.camp.free })}
          </p>
        </>
      ) : (
        <p className="mt-1 text-sm">{t('camp.noneOpen')}</p>
      )}
    </section>
  )
}
