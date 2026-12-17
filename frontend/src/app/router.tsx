import { createBrowserRouter, Link, type RouteObject } from 'react-router'
import { EmptyState, ErrorState, Loading } from '@/components/feedback'
import { NotBuilt } from '@/features/landing/NotBuiltPage'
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
      {
        path: '/camp',
        element: (
          <RequireRole roles={['camp_manager']}>
            <NotBuilt screen="camp manager" />
          </RequireRole>
        ),
      },
      {
        path: '*',
        element: (
          <EmptyState title="No such page">
            <Link className="text-accent underline" to="/">
              Go to the start
            </Link>
          </EmptyState>
        ),
      },
    ],
  },
]

export const createRouter = () => createBrowserRouter(routes)
