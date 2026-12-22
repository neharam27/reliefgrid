import { Command } from 'cmdk'
import { useMemo } from 'react'
import { useTranslation } from 'react-i18next'
import type { HelpRequest } from '@/lib/api/types'
import { URGENCY } from '@/lib/domain'
import { LAYERS, useDashboard, type Tab } from './state'

const TABS = ['requests', 'review', 'camps', 'stats'] as const

const MAX_REQUESTS = 120

interface Props {
  open: boolean
  onClose: () => void
  board: HelpRequest[]
  setTab: (tab: Tab) => void
  setFilter: (patch: { status?: string; urgency?: string; need?: string; q?: string }) => void
  toggleTheme: () => void
  showHelp: () => void
  /** Only in demo mode. */
  replay?: { running: boolean; start: () => void; stop: () => void }
}

/**
 * Every word typed must appear in the entry. The library's own matching accepts letters
 * scattered across a long description, so "velach" would find unrelated requests.
 */
export const matches = (value: string, search: string): number => {
  const text = value.toLowerCase()
  const words = search.toLowerCase().split(/\s+/).filter(Boolean)
  return words.every((word) => text.includes(word)) ? 1 : 0
}

/** Ctrl or Cmd + K: jump to a request, switch view, filter, toggle a layer. */
export function CommandPalette({
  open,
  onClose,
  board,
  setTab,
  setFilter,
  toggleTheme,
  showHelp,
  replay,
}: Props) {
  const { t } = useTranslation()
  const { select, toggleLayer } = useDashboard()
  const recent = useMemo(
    () =>
      [...board].sort((a, b) => b.created_at.localeCompare(a.created_at)).slice(0, MAX_REQUESTS),
    [board],
  )
  const run = (action: () => void) => () => {
    onClose()
    action()
  }

  return (
    <Command.Dialog
      open={open}
      onOpenChange={(next) => !next && onClose()}
      label={t('shortcuts.palette')}
      filter={matches}
      overlayClassName="fixed inset-0 z-40 bg-black/50"
      contentClassName="fixed top-[15%] left-1/2 z-50 w-[min(34rem,calc(100vw-2rem))] -translate-x-1/2 overflow-hidden rounded-panel border border-line bg-elev text-ink shadow-2xl"
    >
      <Command.Input
        placeholder={t('palette.placeholder')}
        className="w-full border-b border-line bg-transparent px-4 py-3 text-sm outline-none"
      />
      <Command.List className="max-h-80 overflow-y-auto p-2 text-sm">
        <Command.Empty className="px-3 py-6 text-center text-dim">
          {t('palette.empty')}
        </Command.Empty>

        <Command.Group
          heading={t('palette.goTo')}
          className="text-xs text-dim [&_[cmdk-item]]:text-ink"
        >
          {TABS.map((tab) => (
            <Item key={tab} onSelect={run(() => setTab(tab))}>
              {t(`palette.tab.${tab}`)}
            </Item>
          ))}
        </Command.Group>

        <Command.Group
          heading={t('palette.show')}
          className="text-xs text-dim [&_[cmdk-item]]:text-ink"
        >
          <Item
            onSelect={run(() => {
              setTab('requests')
              setFilter({ status: '', urgency: 'critical' })
            })}
          >
            {t('palette.critical')}
          </Item>
          <Item
            onSelect={run(() => {
              setTab('requests')
              setFilter({ status: 'open', urgency: '' })
            })}
          >
            {t('palette.openOnly')}
          </Item>
          <Item onSelect={run(() => setFilter({ status: '', urgency: '', need: '', q: '' }))}>
            {t('palette.clear')}
          </Item>
          {LAYERS.map((layer) => (
            <Item key={layer} onSelect={run(() => toggleLayer(layer))}>
              {t('palette.toggleLayer', { layer: t(`layers.${layer}`) })}
            </Item>
          ))}
        </Command.Group>

        <Command.Group
          heading={t('palette.other')}
          className="text-xs text-dim [&_[cmdk-item]]:text-ink"
        >
          {replay && (
            <Item onSelect={run(replay.running ? replay.stop : replay.start)}>
              {replay.running ? t('replay.paletteStop') : t('replay.paletteStart')}
            </Item>
          )}
          <Item onSelect={run(toggleTheme)}>{t('palette.theme')}</Item>
          <Item onSelect={run(showHelp)}>{t('shortcuts.title')}</Item>
        </Command.Group>

        <Command.Group
          heading={t('coord.tabs.requests')}
          className="text-xs text-dim [&_[cmdk-item]]:text-ink"
        >
          {recent.map((r) => (
            <Item
              key={r.id}
              value={`${r.id} ${r.area ?? ''} ${r.summary_en ?? r.description ?? ''} ${r.urgency}`}
              onSelect={run(() => select(r.id))}
            >
              <span className="w-16 shrink-0 text-xs">{URGENCY[r.urgency].label}</span>
              <span className="truncate">
                {r.area ?? t('ticker.unknownPlace')} · {r.summary_en ?? r.description}
              </span>
            </Item>
          ))}
        </Command.Group>
      </Command.List>
    </Command.Dialog>
  )
}

function Item({
  children,
  value,
  onSelect,
}: {
  children: React.ReactNode
  value?: string
  onSelect: () => void
}) {
  return (
    <Command.Item
      value={value}
      onSelect={onSelect}
      className="flex cursor-pointer items-center gap-2 rounded-control px-3 py-2 data-[selected=true]:bg-accent/15"
    >
      {children}
    </Command.Item>
  )
}
