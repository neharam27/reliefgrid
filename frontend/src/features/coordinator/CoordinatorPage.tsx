import * as Tabs from '@radix-ui/react-tabs'
import { AnimatePresence } from 'framer-motion'
import { Command, LogOut, MessageSquareText } from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router'
import { ThemeToggle, useTheme } from '@/app/theme'
import { ErrorState, LiveDot, Loading } from '@/components/feedback'
import { LanguageToggle } from '@/components/LanguageToggle'
import { Button } from '@/components/ui/button'
import { signOut } from '@/features/auth/session'
import { useAuth } from '@/features/auth/store'
import { api, unwrap } from '@/lib/api/client'
import type { Camp } from '@/lib/api/types'
import { cn } from '@/lib/cn'
import { CampsTab } from './CampsTab'
import { CommandMap } from './CommandMap'
import { CommandPalette } from './CommandPalette'
import { DetailDrawer } from './DetailDrawer'
import { KpiStrip } from './KpiStrip'
import { LayerControl } from './LayerControl'
import { useBoard, useCamps, useDecision, useVolunteers } from './queries'
import { RequestsTab, useFilters } from './RequestsTab'
import { ReviewTab, reviewQueue, useReviewActions } from './ReviewTab'
import { ShortcutHelp } from './ShortcutHelp'
import { SmsSimulator } from './SmsSimulator'
import { StatsTab } from './StatsTab'
import { useKeys, type Key } from './shortcuts'
import { useReplay, useReplayControls } from './replay/queries'
import { ReplayBar } from './replay/ReplayBar'
import { takeReplayRequest } from './replay/request'
import { useDashboard, type Tab } from './state'
import { Ticker } from './Ticker'
import { Toasts, notify } from './toast'
import { useLiveFeed } from './live'

const TABS: Tab[] = ['requests', 'review', 'camps', 'stats']

export function CoordinatorPage() {
  const { t } = useTranslation()
  const theme = useTheme('coord')
  const user = useAuth((s) => s.user)
  const connection = useDashboard((s) => s.connection)
  const { selectedId, select, editing, setEditing } = useDashboard()
  const [params, setParams] = useSearchParams()
  const [, setFilter] = useFilters()
  const [palette, setPalette] = useState(false)
  const [help, setHelp] = useState(false)
  const [simulator, setSimulator] = useState(false)
  const config = useQuery({
    queryKey: ['public-config'],
    queryFn: () => unwrap(api.GET('/api/v1/public/config')),
    staleTime: Infinity,
  })
  const toggleTheme = () =>
    document.querySelector<HTMLButtonElement>('[data-theme-toggle] button')?.click()

  const demo = Boolean(config.data?.demo_mode)
  const replay = useReplay(demo)
  const replayControls = useReplayControls()
  const replaying = replay.data?.state === 'running'
  const startReplay = replayControls.start

  // The landing page's replay button leads here, by way of signing in.
  useEffect(() => {
    if (demo && takeReplayRequest()) startReplay()
  }, [demo, startReplay])

  useLiveFeed()
  const board = useBoard()
  const camps = useCamps()
  const volunteers = useVolunteers()
  const decide = useDecision()
  const act = useReviewActions()

  const tab = (TABS.find((name) => name === params.get('tab')) ?? 'requests') as Tab
  const setTab = useCallback(
    (next: Tab) =>
      setParams(
        (p) => {
          const n = new URLSearchParams(p)
          n.set('tab', next)
          return n
        },
        { replace: true },
      ),
    [setParams],
  )

  const rows = useMemo(() => board.data ?? [], [board.data])
  const queue = useMemo(() => reviewQueue(rows), [rows])

  const move = useCallback(
    (step: 1 | -1) => {
      if (queue.length === 0) return
      const at = queue.findIndex((r) => r.id === selectedId)
      const next =
        queue[
          at < 0 ? (step === 1 ? 0 : queue.length - 1) : (at + step + queue.length) % queue.length
        ]
      if (next) select(next.id)
      setTab('review')
    },
    [queue, selectedId, select, setTab],
  )

  /** After a decision, go on to the next request that is waiting. */
  const advance = useCallback(
    (decidedId: string) => {
      const waiting = queue.filter((r) => r.id !== decidedId)
      const at = queue.findIndex((r) => r.id === decidedId)
      select((waiting[Math.min(Math.max(at, 0), waiting.length - 1)] ?? null)?.id ?? null)
    },
    [queue, select],
  )

  const onKey = useCallback(
    (key: Key) => {
      const current = rows.find((r) => r.id === selectedId)
      if (key === '?') return setHelp(true)
      if (key === 'Escape') return editing ? setEditing(false) : select(null)
      if (key === 'j') return move(1)
      if (key === 'k') return move(-1)
      if (!current) return
      if (key === 'e') return setEditing(true)
      if (key === 'm') {
        if (!current.cluster_id || current.is_primary) {
          return notify(t('coord.selectDuplicate'), 'error')
        }
        return decide.mutate(
          { kind: 'merge', id: current.id, clusterId: current.cluster_id },
          {
            onSuccess: () => notify(t('coord.merged')),
            onError: (error) => notify(error.message, 'error'),
          },
        )
      }
      if (current.status !== 'needs_review') return
      act(current, key === 'a' ? 'approve' : 'reject')
      advance(current.id)
    },
    [rows, selectedId, editing, setEditing, select, move, act, advance, decide, t],
  )
  useKeys(onKey, palette || help)

  useEffect(() => {
    const listen = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        setPalette((open) => !open)
      }
    }
    window.addEventListener('keydown', listen)
    return () => window.removeEventListener('keydown', listen)
  }, [])

  const focusCamp = (camp: Camp) => {
    setTab('camps')
    useDashboard.getState().select(null)
    document.dispatchEvent(new CustomEvent('rg:fly', { detail: [camp.lng, camp.lat] }))
  }

  return (
    <div className="flex h-dvh flex-col bg-bg text-ink">
      <header className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-line px-3 py-2">
        <h1 className="shrink-0 text-lg font-semibold">ReliefGrid</h1>
        {/* All eight figures do not fit beside the buttons until the screen is very wide, so
            until then they have a row of their own rather than hiding some off to the side. */}
        <div className="order-last w-full min-w-0 min-[1680px]:order-none min-[1680px]:w-auto min-[1680px]:flex-1">
          <KpiStrip />
        </div>
        <span className="ml-auto min-[1680px]:hidden" />
        <LiveDot state={connection} />
        {config.data?.demo_mode && (
          <Button
            variant="outline"
            size="sm"
            onClick={() => setSimulator((open) => !open)}
            aria-pressed={simulator}
          >
            <MessageSquareText aria-hidden className="size-3.5" />
            <span className="hidden xl:inline">{t('coord.simulate')}</span>
            <span className="sr-only xl:hidden">{t('coord.simulate')}</span>
          </Button>
        )}
        <Button
          variant="outline"
          size="sm"
          onClick={() => setPalette(true)}
          aria-label={t('coord.openPalette')}
        >
          <Command aria-hidden className="size-3.5" />
          <span className="hidden xl:inline">{t('coord.ctrlK')}</span>
        </Button>
        <LanguageToggle />
        <span data-theme-toggle>
          <ThemeToggle area="coord" />
        </span>
        <Button
          variant="ghost"
          size="icon"
          onClick={() => void signOut()}
          aria-label={t('admin.signOutAs', { name: user?.name ?? '' })}
        >
          <LogOut aria-hidden className="size-4" />
        </Button>
      </header>

      <div className="grid min-h-0 flex-1 grid-rows-[minmax(14rem,45%)_1fr] lg:grid-cols-[1fr_26rem] lg:grid-rows-1">
        <main className="relative min-h-0" aria-label={t('coord.map')}>
          <CommandMap
            theme={theme}
            requests={rows}
            camps={camps.data ?? []}
            volunteers={volunteers.data ?? []}
            onSelectCamp={focusCamp}
          />
          <div className="pointer-events-none absolute inset-0 flex flex-col justify-between p-3">
            <div className="flex min-h-0 items-start justify-between gap-3">
              <div className="pointer-events-auto w-fit">
                <LayerControl />
              </div>
              {simulator && (
                <div className="pointer-events-auto flex max-h-[70%] min-h-0 flex-col">
                  <SmsSimulator onClose={() => setSimulator(false)} />
                </div>
              )}
            </div>
            <div className="pointer-events-auto flex min-h-0 flex-col gap-2">
              {/* A small map has no room for both, and the replay is the thing to watch. */}
              <div className={cn(replaying && 'max-lg:hidden')}>
                <Ticker />
              </div>
              {demo && (
                <ReplayBar
                  status={replay.data}
                  onStop={replayControls.stop}
                  onAgain={replayControls.start}
                  starting={replayControls.starting}
                />
              )}
            </div>
          </div>
        </main>

        <aside
          className="relative flex min-h-0 flex-col border-l border-line bg-elev"
          aria-label={t('coord.panels.requests')}
        >
          <Tabs.Root
            value={tab}
            onValueChange={(v) => setTab(v as Tab)}
            className="flex min-h-0 flex-1 flex-col"
          >
            <Tabs.List className="flex border-b border-line" aria-label={t('coord.panels.label')}>
              {TABS.map((value) => (
                <Tabs.Trigger
                  key={value}
                  value={value}
                  className={cn(
                    // Tamil words run longer than English ones, so the tabs are kept snug.
                    'min-w-0 flex-1 px-1 py-2.5 text-[13px] whitespace-nowrap text-dim',
                    'data-[state=active]:border-b-2 data-[state=active]:border-accent data-[state=active]:text-ink',
                  )}
                >
                  {t(`coord.tabs.${value}`)}
                  {value === 'review' && queue.length > 0 && (
                    <span
                      data-testid="review-count"
                      className="num ml-1.5 rounded-full bg-accent px-1.5 py-0.5 text-[11px] text-accent-ink"
                    >
                      {queue.length}
                    </span>
                  )}
                </Tabs.Trigger>
              ))}
            </Tabs.List>
            <Tabs.Content value="requests" className="min-h-0 flex-1 data-[state=inactive]:hidden">
              {board.isPending ? (
                <Loading label={t('coord.loadingRequests')} />
              ) : board.isError ? (
                <ErrorState message={board.error.message} onRetry={() => void board.refetch()} />
              ) : (
                <RequestsTab board={rows} />
              )}
            </Tabs.Content>
            <Tabs.Content value="review" className="min-h-0 flex-1 data-[state=inactive]:hidden">
              <ReviewTab board={rows} />
            </Tabs.Content>
            <Tabs.Content value="camps" className="min-h-0 flex-1 data-[state=inactive]:hidden">
              <CampsTab onFocus={focusCamp} />
            </Tabs.Content>
            <Tabs.Content value="stats" className="min-h-0 flex-1 data-[state=inactive]:hidden">
              <StatsTab />
            </Tabs.Content>
          </Tabs.Root>
          <AnimatePresence>
            {selectedId && <DetailDrawer key="drawer" onAdvance={advance} />}
          </AnimatePresence>
        </aside>
      </div>

      <CommandPalette
        open={palette}
        onClose={() => setPalette(false)}
        board={rows}
        setTab={setTab}
        setFilter={setFilter}
        toggleTheme={toggleTheme}
        showHelp={() => setHelp(true)}
        replay={
          demo
            ? { running: replaying, start: replayControls.start, stop: replayControls.stop }
            : undefined
        }
      />
      <ShortcutHelp open={help} onClose={() => setHelp(false)} />
      <Toasts />
    </div>
  )
}
