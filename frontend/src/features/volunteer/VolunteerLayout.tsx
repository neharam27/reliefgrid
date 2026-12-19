import { ClipboardList, MapPinned } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { NavLink, Outlet } from 'react-router'
import { useTheme } from '@/app/theme'
import { Loading, OfflineBanner } from '@/components/feedback'
import { LanguageToggle } from '@/components/LanguageToggle'
import { cn } from '@/lib/cn'
import { RejectedBanners } from './offline/RejectedBanners'
import { useVolunteerSync } from './offline/sync'
import { SyncIndicator } from './offline/SyncIndicator'
import { useOutbox } from './offline/useLive'
import { useVolunteer } from './useVolunteer'

const TABS = [
  { to: '/volunteer', label: 'volunteer.nearby', icon: MapPinned, end: true },
  { to: '/volunteer/mine', label: 'volunteer.myTasks', icon: ClipboardList, end: false },
]

export function VolunteerLayout() {
  const { t } = useTranslation()
  useTheme('field')
  const user = useVolunteer()
  const ready = useVolunteerSync(user.id)
  const waiting = (useOutbox() ?? []).filter(
    (item) => item.state === 'pending' || item.state === 'sending',
  ).length

  return (
    <div className="mx-auto flex h-dvh max-w-2xl flex-col">
      <header className="flex items-center justify-between border-b border-line px-4 py-1">
        <p className="font-semibold">ReliefGrid</p>
        <div className="flex items-center gap-1">
          <LanguageToggle />
          {ready && <SyncIndicator />}
        </div>
      </header>
      <OfflineBanner
        message={
          waiting === 0
            ? t('volunteer.offlineSaved')
            : t('volunteer.offlineWaiting', { count: waiting })
        }
      />
      {/* Not before the store is known to be this volunteer's. */}
      {ready && <RejectedBanners />}
      <main className="min-h-0 flex-1">{ready ? <Outlet /> : <Loading />}</main>
      <nav
        aria-label={t('volunteer.nav')}
        className="grid grid-cols-2 border-t border-line bg-elev"
      >
        {TABS.map(({ to, label, icon: Icon, end }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            className={({ isActive }) =>
              cn(
                'flex min-h-14 flex-col items-center justify-center gap-0.5 text-xs font-medium',
                isActive ? 'text-accent' : 'text-dim',
              )
            }
          >
            <Icon aria-hidden className="size-5" />
            {t(label)}
          </NavLink>
        ))}
      </nav>
    </div>
  )
}
