import { ClipboardList, MapPinned } from 'lucide-react'
import { NavLink, Outlet } from 'react-router'
import { useTheme } from '@/app/theme'
import { Loading, OfflineBanner } from '@/components/feedback'
import { cn } from '@/lib/cn'
import { RejectedBanners } from './offline/RejectedBanners'
import { useVolunteerSync } from './offline/sync'
import { SyncIndicator } from './offline/SyncIndicator'
import { useOutbox } from './offline/useLive'
import { useVolunteer } from './useVolunteer'

const TABS = [
  { to: '/volunteer', label: 'Nearby', icon: MapPinned, end: true },
  { to: '/volunteer/mine', label: 'My tasks', icon: ClipboardList, end: false },
]

function offlineMessage(waiting: number): string {
  if (waiting === 0) return 'You’re offline. What you do is saved and sent later.'
  return `You’re offline. ${waiting} ${waiting === 1 ? 'change' : 'changes'} waiting to sync.`
}

export function VolunteerLayout() {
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
        {ready && <SyncIndicator />}
      </header>
      <OfflineBanner message={offlineMessage(waiting)} />
      {/* Not before the store is known to be this volunteer's. */}
      {ready && <RejectedBanners />}
      <main className="min-h-0 flex-1">{ready ? <Outlet /> : <Loading />}</main>
      <nav aria-label="Volunteer" className="grid grid-cols-2 border-t border-line bg-elev">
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
            {label}
          </NavLink>
        ))}
      </nav>
    </div>
  )
}
