/** What the dashboard is showing. Server data stays in the query cache. */
import { create } from 'zustand'
import type { HelpRequest } from '@/lib/api/types'
import type { LiveEvent } from '@/lib/ws'
import type { ConnectionState } from '@/lib/ws'

export const TICKER_LENGTH = 30

export const LAYERS = {
  requests: 'Requests',
  duplicates: 'Duplicate reports linked',
  heatmap: 'Heat map of open need',
  camps: 'Relief camps',
  volunteers: 'Volunteers',
} as const
export type Layer = keyof typeof LAYERS

export type Tab = 'requests' | 'review' | 'camps' | 'stats'

export interface TickerItem {
  key: string
  what: 'new' | 'claimed' | 'status'
  at: string
  request: HelpRequest
}

interface DashboardState {
  connection: ConnectionState
  ticker: TickerItem[]
  selectedId: string | null
  hoveredId: string | null
  layers: Record<Layer, boolean>
  editing: boolean
  setEditing: (editing: boolean) => void
  mapError: string | null
  setMapError: (message: string | null) => void
  setConnection: (connection: ConnectionState) => void
  announce: (request: HelpRequest, before: HelpRequest | undefined, event: LiveEvent) => void
  select: (id: string | null) => void
  hover: (id: string | null) => void
  toggleLayer: (layer: Layer) => void
}

export const useDashboard = create<DashboardState>()((set) => ({
  connection: 'connecting',
  ticker: [],
  selectedId: null,
  hoveredId: null,
  layers: { requests: true, duplicates: true, heatmap: true, camps: true, volunteers: true },
  editing: false,
  setEditing: (editing) => set({ editing }),
  mapError: null,
  setMapError: (mapError) => set({ mapError }),
  setConnection: (connection) => set({ connection }),
  announce: (request, before, event) => {
    const what =
      event.type === 'request.created'
        ? 'new'
        : event.type === 'request.claimed'
          ? 'claimed'
          : before && before.status !== request.status
            ? 'status'
            : null
    if (!what) return // an edit is not news
    const item: TickerItem = {
      key: event.id ?? `${request.id}-${request.version}`,
      what,
      at: event.ts ?? request.updated_at,
      request,
    }
    set((state) => ({ ticker: [item, ...state.ticker].slice(0, TICKER_LENGTH) }))
  },
  select: (selectedId) => set({ selectedId, editing: false }),
  hover: (hoveredId) => set({ hoveredId }),
  toggleLayer: (layer) =>
    set((state) => ({ layers: { ...state.layers, [layer]: !state.layers[layer] } })),
}))
