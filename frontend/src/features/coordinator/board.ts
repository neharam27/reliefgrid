/** The requests the dashboard holds, kept current by live events. */
import type { HelpRequest } from '@/lib/api/types'
import { URGENCY } from '@/lib/domain'

export const ACTIVE_STATUSES = [
  'needs_review',
  'open',
  'claimed',
  'en_route',
  'on_site',
  'unreachable',
] as const

export const isActive = (request: HelpRequest) =>
  (ACTIVE_STATUSES as readonly string[]).includes(request.status)

/** Inserts or replaces by id. A snapshot older than the one held is ignored. */
export function upsert(board: HelpRequest[], incoming: HelpRequest): HelpRequest[] {
  const index = board.findIndex((r) => r.id === incoming.id)
  if (index < 0) return [incoming, ...board]
  const held = board[index]
  if (held && held.version > incoming.version) return board
  const next = board.slice()
  next[index] = incoming
  return next
}

/** Events that arrived while a fetch was on its way, so its older answer cannot undo them. */
const recent: { at: number; request: HelpRequest }[] = []
const KEEP = 500

export function remember(request: HelpRequest): void {
  recent.push({ at: performance.now(), request })
  if (recent.length > KEEP) recent.splice(0, recent.length - KEEP)
}

export const since = (rows: HelpRequest[], started: number): HelpRequest[] =>
  recent.filter((e) => e.at >= started).reduce((board, e) => upsert(board, e.request), rows)

/** Most urgent first, then longest waiting: the order to review in. */
export const reviewOrder = (a: HelpRequest, b: HelpRequest) =>
  URGENCY[b.urgency].rank - URGENCY[a.urgency].rank || a.created_at.localeCompare(b.created_at)

export interface BoardFilters {
  status: string
  urgency: string
  need: string
  q: string
}

/** `status` is a status name, "all", or empty for everything still active. */
export function applyFilters(board: HelpRequest[], filters: BoardFilters): HelpRequest[] {
  const needle = filters.q.trim().toLowerCase()
  return board
    .filter((r) => {
      if (
        filters.status === ''
          ? !isActive(r)
          : filters.status !== 'all' && r.status !== filters.status
      )
        return false
      if (filters.urgency && r.urgency !== filters.urgency) return false
      if (filters.need && !r.need_types.includes(filters.need)) return false
      if (!needle) return true
      return [r.description, r.summary_en, r.area, r.location_text, r.contact_phone, r.id]
        .filter(Boolean)
        .some((text) => String(text).toLowerCase().includes(needle))
    })
    .sort((a, b) => b.created_at.localeCompare(a.created_at))
}
