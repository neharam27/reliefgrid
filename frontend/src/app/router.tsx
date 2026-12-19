import { useTranslation } from 'react-i18next'
import { createBrowserRouter, Link, type RouteObject } from 'react-router'
import { EmptyState, ErrorState, Loading } from '@/components/feedback'
import { RequireRole } from './guards'
import { Root } from './Root'

const Crashed = () => (
  <ErrorState
    message="This page failed to load. Check your connection and reload."
    onRetry={() => window.location.reload()}
  />
)

export const routes: RouteObject[] = [
  {
    element: <Root />,
    errorElement: <Crashed />,
    hydrateFallbackElement: <Loading />,
    children: [
      { path: '/', lazy: () => import('@/features/landing/HomePage') },
      { path: '/login', lazy: () => import('@/features/auth/LoginPage') },
      { path: '/report', lazy: () => import('@/features/report/ReportPage') },
      { path: '/track/:id', lazy: () => import('@/features/track/TrackPage') },
      {
        path: '/coord',
        lazy: async () => {
          const { CoordinatorPage } = await import('@/features/coordinator/CoordinatorPage')
          return {
            element: (
              <RequireRole roles={['coordinator', 'admin']}>
                <CoordinatorPage />
              </RequireRole>
            ),
          }
        },
      },
      {
        path: '/volunteer',
        lazy: async () => {
          const { VolunteerLayout } = await import('@/features/volunteer/VolunteerLayout')
          return {
            element: (
              <RequireRole roles={['volunteer']}>
                <VolunteerLayout />
              </RequireRole>
            ),
          }
        },
        children: [
          { index: true, lazy: () => import('@/features/volunteer/nearby/NearbyPage') },
          { path: 'mine', lazy: () => import('@/features/volunteer/my-tasks/MinePage') },
          { path: 'tasks/:id', lazy: () => import('@/features/volunteer/task-detail/TaskPage') },
        ],
      },
      { path: '/status', lazy: () => import('@/features/status/StatusPage') },
      {
        path: '/camp',
        lazy: async () => {
          const { Component } = await import('@/features/camps/CampPage')
          return {
            element: (
              <RequireRole roles={['camp_manager']}>
                <Component />
              </RequireRole>
            ),
          }
        },
      },
      {
        path: '/admin',
        lazy: async () => {
          const { Component } = await import('@/features/admin/AdminPage')
          return {
            element: (
              <RequireRole roles={['admin']}>
                <Component />
              </RequireRole>
            ),
          }
        },
      },
      {
        path: '*',
        element: <NotFound />,
      },
    ],
  },
]

function NotFound() {
  const { t } = useTranslation()
  return (
    <EmptyState title={t('guard.noPage')}>
      <Link className="text-accent underline" to="/">
        {t('guard.goStart')}
      </Link>
    </EmptyState>
  )
}

export const createRouter = () => createBrowserRouter(routes)
