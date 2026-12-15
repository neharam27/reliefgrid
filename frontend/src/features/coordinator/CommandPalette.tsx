import { Command } from 'cmdk'
import { useMemo } from 'react'
import type { HelpRequest } from '@/lib/api/types'
import { URGENCY } from '@/lib/domain'
import { LAYERS, useDashboard, type Layer, type Tab } from './state'

const MAX_REQUESTS = 120

interface Props {
  open: boolean
  onClose: () => void
  board: HelpRequest[]
  setTab: (tab: Tab) => void
  setFilter: (patch: { status?: string; urgency?: string; need?: string; q?: string }) => void
  toggleTheme: () => void
  showHelp: () => void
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
}: Props) {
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
      label="Command palette"
      filter={matches}
      overlayClassName="fixed inset-0 z-40 bg-black/50"
      contentClassName="fixed top-[15%] left-1/2 z-50 w-[min(34rem,calc(100vw-2rem))] -translate-x-1/2 overflow-hidden rounded-panel border border-line bg-elev text-ink shadow-2xl"
    >
      <Command.Input
        placeholder="Type a command, or an area, id or words from a request"
        className="w-full border-b border-line bg-transparent px-4 py-3 text-sm outline-none"
      />
      <Command.List className="max-h-80 overflow-y-auto p-2 text-sm">
        <Command.Empty className="px-3 py-6 text-center text-dim">Nothing matches.</Command.Empty>

        <Command.Group heading="Go to" className="text-xs text-dim [&_[cmdk-item]]:text-ink">
          {(
            [
              ['requests', 'Requests'],
              ['review', 'Review queue'],
              ['camps', 'Camps'],
              ['stats', 'Statistics'],
            ] as const
          ).map(([tab, label]) => (
            <Item key={tab} onSelect={run(() => setTab(tab))}>
              {label}
            </Item>
          ))}
        </Command.Group>

        <Command.Group heading="Show" className="text-xs text-dim [&_[cmdk-item]]:text-ink">
          <Item
            onSelect={run(() => {
              setTab('requests')
              setFilter({ status: '', urgency: 'critical' })
            })}
          >
            Critical requests only
          </Item>
          <Item
            onSelect={run(() => {
              setTab('requests')
              setFilter({ status: 'open', urgency: '' })
            })}
          >
            Open requests only
          </Item>
          <Item onSelect={run(() => setFilter({ status: '', urgency: '', need: '', q: '' }))}>
            Clear all filters
          </Item>
          {(Object.keys(LAYERS) as Layer[]).map((layer) => (
            <Item key={layer} onSelect={run(() => toggleLayer(layer))}>
              Toggle map layer: {LAYERS[layer]}
            </Item>
          ))}
        </Command.Group>

        <Command.Group heading="Other" className="text-xs text-dim [&_[cmdk-item]]:text-ink">
          <Item onSelect={run(toggleTheme)}>Switch between dark and light</Item>
          <Item onSelect={run(showHelp)}>Keyboard shortcuts</Item>
        </Command.Group>

        <Command.Group heading="Requests" className="text-xs text-dim [&_[cmdk-item]]:text-ink">
          {recent.map((r) => (
            <Item
              key={r.id}
              value={`${r.id} ${r.area ?? ''} ${r.summary_en ?? r.description ?? ''} ${r.urgency}`}
              onSelect={run(() => select(r.id))}
            >
              <span className="w-16 shrink-0 text-xs">{URGENCY[r.urgency].label}</span>
              <span className="truncate">
                {r.area ?? 'Location unknown'} · {r.summary_en ?? r.description}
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
