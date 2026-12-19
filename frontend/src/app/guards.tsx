import { useEffect, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, Navigate, useLocation } from 'react-router'
import { EmptyState, Loading } from '@/components/feedback'
import { Button } from '@/components/ui/button'
import { refreshSession, signOut } from '@/features/auth/session'
import { HOME_FOR, useAuth } from '@/features/auth/store'
import type { Role } from '@/lib/api/types'

/** Shows the page only to these roles. The API enforces the same; this is for the user. */
export function RequireRole({ roles, children }: { roles: Role[]; children: ReactNode }) {
  const { t } = useTranslation()
  const { status, user } = useAuth()
  const location = useLocation()

  useEffect(() => {
    if (status === 'loading') void refreshSession()
  }, [status])

  if (status === 'loading') return <Loading label={t('guard.signingIn')} />
  if (status === 'signedOut' || !user) {
    const next = encodeURIComponent(location.pathname + location.search)
    return <Navigate to={`/login?next=${next}`} replace />
  }
  if (!roles.includes(user.role)) {
    return (
      <div className="mx-auto max-w-sm pt-16">
        <EmptyState title={t('guard.notForYou')}>
          <Link className="text-accent underline" to={HOME_FOR[user.role]}>
            {t('guard.goHome')}
          </Link>
        </EmptyState>
        <div className="flex justify-center">
          <Button variant="outline" onClick={() => void signOut()}>
            {t('common.signOut')}
          </Button>
        </div>
      </div>
    )
  }
  return children
}
