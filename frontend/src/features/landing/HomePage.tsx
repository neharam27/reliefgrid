/** The front door: what ReliefGrid is, live numbers, and a way into every role. */
import { useQuery } from '@tanstack/react-query'
import { useReducedMotion } from 'framer-motion'
import {
  Brain,
  ClipboardCheck,
  HandHelping,
  Inbox,
  ListOrdered,
  Play,
  type LucideIcon,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import { useTheme } from '@/app/theme'
import { LanguageToggle } from '@/components/LanguageToggle'
import { KpiCard } from '@/components/metrics'
import { Button } from '@/components/ui/button'
import { AreaMap } from '@/features/status/AreaMap'
import { usePublicStatus } from '@/features/status/queries'
import { requestReplay } from '@/features/coordinator/replay/request'
import { api, unwrap } from '@/lib/api/client'
import { cn } from '@/lib/cn'

const STEPS: { key: string; icon: LucideIcon }[] = [
  { key: 'intake', icon: Inbox },
  { key: 'queue', icon: ListOrdered },
  { key: 'ai', icon: Brain },
  { key: 'review', icon: ClipboardCheck },
  { key: 'volunteer', icon: HandHelping },
]

/** Lights each step in turn, so the order reads at a glance. Still for anyone who asks for less motion. */
function Pipeline() {
  const { t } = useTranslation()
  const still = useReducedMotion()
  const [active, setActive] = useState(0)
  useEffect(() => {
    if (still) return
    const timer = setInterval(() => setActive((i) => (i + 1) % STEPS.length), 1600)
    return () => clearInterval(timer)
  }, [still])

  return (
    <ol className="grid gap-3 sm:grid-cols-5" aria-label={t('landing.howTitle')}>
      {STEPS.map(({ key, icon: Icon }, index) => (
        <li
          key={key}
          data-active={!still && index === active}
          className={cn(
            'glass relative rounded-panel border p-4 transition-all duration-500',
            !still && index === active
              ? 'border-accent shadow-[0_0_24px_-6px_var(--accent)]'
              : 'border-line',
          )}
        >
          <span className="num text-xs text-dim">{index + 1}</span>
          <Icon aria-hidden className="my-2 size-6 text-accent" />
          <h3 className="font-semibold">{t(`landing.steps.${key}.title`)}</h3>
          <p className="mt-1 text-sm text-dim">{t(`landing.steps.${key}.body`)}</p>
        </li>
      ))}
    </ol>
  )
}

const ROLES = [
  { login: 'coord', key: 'coord' },
  { login: 'boat', key: 'volunteer' },
  { login: 'camp', key: 'camp' },
  { login: 'admin', key: 'admin' },
] as const

export function Component() {
  const { t } = useTranslation()
  useTheme('coord')
  const status = usePublicStatus()
  const config = useQuery({
    queryKey: ['public-config'],
    queryFn: () => unwrap(api.GET('/api/v1/public/config')),
    staleTime: Infinity,
  })
  const totals = status.data?.totals

  return (
    <div className="min-h-dvh">
      <header className="mx-auto flex max-w-6xl items-center justify-between gap-3 px-4 py-3">
        <p className="text-lg font-semibold">ReliefGrid</p>
        <nav aria-label={t('landing.navLabel')} className="flex items-center gap-1 sm:gap-3">
          <Button asChild variant="ghost" size="sm">
            <Link to="/status">{t('landing.statusLink')}</Link>
          </Button>
          <Button asChild variant="ghost" size="sm">
            <Link to="/login">{t('common.signIn')}</Link>
          </Button>
          <LanguageToggle />
        </nav>
      </header>

      <main className="mx-auto max-w-6xl space-y-16 px-4 pb-20">
        <section className="grid items-center gap-8 pt-6 lg:grid-cols-2">
          <div>
            <h1 className="text-4xl leading-tight font-semibold sm:text-5xl">
              {t('landing.headline')}
            </h1>
            <p className="mt-4 max-w-prose text-lg text-dim">{t('landing.problem')}</p>
            <div className="mt-6 flex flex-wrap gap-3">
              <Button asChild size="lg">
                <Link to="/report">{t('landing.needHelp')}</Link>
              </Button>
              <Button asChild size="lg" variant="outline">
                <Link to="/status">{t('landing.seeStatus')}</Link>
              </Button>
              {config.data?.demo_mode && (
                <Button asChild size="lg" variant="ghost">
                  <Link to="/login?as=coord@demo" onClick={requestReplay}>
                    <Play aria-hidden className="size-4" /> {t('replay.watch')}
                  </Link>
                </Button>
              )}
            </div>
          </div>
          <div
            role="region"
            aria-label={t('status_page.mapLabel')}
            className="h-72 overflow-hidden rounded-panel border border-line lg:h-96"
          >
            <AreaMap areas={status.data?.areas ?? []} theme="command" interactive={false} />
          </div>
        </section>

        <section aria-labelledby="live-heading">
          <h2 id="live-heading" className="mb-3 text-xl font-semibold">
            {t('landing.liveTitle')}
          </h2>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4" data-testid="live-counters">
            <KpiCard label={t('status_page.waiting')} value={totals?.waiting ?? null} />
            <KpiCard label={t('status_page.beingHelped')} value={totals?.being_helped ?? null} />
            <KpiCard label={t('status_page.resolved')} value={totals?.resolved ?? null} />
            <KpiCard
              label={t('status_page.campsWithSpace')}
              value={totals?.camps_with_space ?? null}
            />
          </div>
        </section>

        <section aria-labelledby="how-heading">
          <h2 id="how-heading" className="mb-3 text-xl font-semibold">
            {t('landing.howTitle')}
          </h2>
          <Pipeline />
        </section>

        <section aria-labelledby="try-heading">
          <h2 id="try-heading" className="text-xl font-semibold">
            {t('landing.tryTitle')}
          </h2>
          <p className="mt-1 max-w-prose text-sm text-dim">
            {config.data?.demo_mode ? t('landing.tryDemo') : t('landing.trySignIn')}
          </p>
          {config.data?.demo_mode && (
            <ul className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {ROLES.map(({ login, key }) => (
                <li key={login} className="glass rounded-panel border border-line p-4">
                  <h3 className="font-semibold">{t(`landing.roles.${key}.title`)}</h3>
                  <p className="mt-1 mb-3 text-sm text-dim">{t(`landing.roles.${key}.body`)}</p>
                  <Button asChild size="sm" variant="outline">
                    <Link to={`/login?as=${login}@demo`}>{t('landing.tryAs')}</Link>
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </section>
      </main>
      <footer className="border-t border-line px-4 py-6 text-center text-sm text-dim">
        {t('landing.footer')}
      </footer>
    </div>
  )
}
