import { Outlet, useLocation } from 'react-router'
import { OfflineBanner } from '@/components/feedback'

export function Root() {
  const { pathname } = useLocation()
  return (
    <>
      {/* The volunteer app has its own banner, which counts what is waiting. */}
      {!pathname.startsWith('/volunteer') && <OfflineBanner />}
      <Outlet />
    </>
  )
}
