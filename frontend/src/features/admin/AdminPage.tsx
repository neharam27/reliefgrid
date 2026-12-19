/** Administration: accounts, organisations, messages the pipeline gave up on, and the audit log. */
import * as Tabs from '@radix-ui/react-tabs'
import { LogOut } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Link, useSearchParams } from 'react-router'
import { ThemeToggle, useTheme } from '@/app/theme'
import { LanguageToggle } from '@/components/LanguageToggle'
import { Button } from '@/components/ui/button'
import { signOut } from '@/features/auth/session'
import { useAuth } from '@/features/auth/store'
import { cn } from '@/lib/cn'
import { AuditTab } from './AuditTab'
import { FailedTab } from './FailedTab'
import { OrganizationsTab } from './OrganizationsTab'
import { UsersTab } from './UsersTab'

const TABS = ['users', 'organizations', 'failed', 'audit'] as const
type Tab = (typeof TABS)[number]

export function Component() {
  const { t } = useTranslation()
  useTheme('coord')
  const user = useAuth((s) => s.user)
  const [params, setParams] = useSearchParams()
  const tab = (TABS.find((name) => name === params.get('tab')) ?? 'users') as Tab

  return (
    <div className="min-h-dvh bg-bg text-ink">
      <header className="flex flex-wrap items-center gap-3 border-b border-line px-4 py-2">
        <h1 className="text-lg font-semibold">ReliefGrid · {t('admin.title')}</h1>
        <nav aria-label={t('admin.links')} className="flex flex-1 items-center gap-1">
          <Button asChild variant="ghost" size="sm">
            <Link to="/coord">{t('admin.controlRoom')}</Link>
          </Button>
          <Button asChild variant="ghost" size="sm">
            <Link to="/status">{t('landing.statusLink')}</Link>
          </Button>
        </nav>
        <LanguageToggle />
        <ThemeToggle area="coord" />
        <Button
          variant="ghost"
          size="icon"
          onClick={() => void signOut()}
          aria-label={t('admin.signOutAs', { name: user?.name ?? '' })}
        >
          <LogOut aria-hidden className="size-4" />
        </Button>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-4">
        <Tabs.Root
          value={tab}
          onValueChange={(next) => setParams({ tab: next }, { replace: true })}
        >
          <Tabs.List
            className="flex flex-wrap border-b border-line"
            aria-label={t('admin.sections')}
          >
            {TABS.map((name) => (
              <Tabs.Trigger
                key={name}
                value={name}
                className={cn(
                  'px-4 py-2.5 text-sm text-dim',
                  'data-[state=active]:border-b-2 data-[state=active]:border-accent data-[state=active]:text-ink',
                )}
              >
                {t(`admin.tabs.${name}`)}
              </Tabs.Trigger>
            ))}
          </Tabs.List>
          <Tabs.Content value="users" className="pt-4">
            <UsersTab />
          </Tabs.Content>
          <Tabs.Content value="organizations" className="pt-4">
            <OrganizationsTab />
          </Tabs.Content>
          <Tabs.Content value="failed" className="pt-4">
            <FailedTab />
          </Tabs.Content>
          <Tabs.Content value="audit" className="pt-4">
            <AuditTab />
          </Tabs.Content>
        </Tabs.Root>
      </main>
    </div>
  )
}
