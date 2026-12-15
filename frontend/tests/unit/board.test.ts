import { describe, expect, it } from 'vitest'
import { applyFilters, remember, reviewOrder, since, upsert } from '@/features/coordinator/board'
import { makeRequest } from '../factories'

const none = { status: '', urgency: '', need: '', q: '' }

describe('upsert', () => {
  it('adds a new request at the front', () => {
    const a = makeRequest()
    const b = makeRequest()
    expect(upsert([a], b).map((r) => r.id)).toEqual([b.id, a.id])
  })

  it('replaces by id without moving it', () => {
    const [a, b] = [makeRequest(), makeRequest()]
    const claimed = { ...a, version: 2, status: 'claimed' as const }
    const result = upsert([a, b], claimed)
    expect(result.map((r) => r.id)).toEqual([a.id, b.id])
    expect(result[0]?.status).toBe('claimed')
  })

  it('ignores a snapshot older than the one it holds', () => {
    const current = makeRequest({ version: 3, status: 'resolved' })
    const board = [current]
    expect(upsert(board, { ...current, version: 2, status: 'open' })).toBe(board)
  })
})

describe('since', () => {
  it('re-applies events that arrived while a fetch was running', () => {
    const fetched = makeRequest({ version: 1 })
    const started = performance.now()
    remember({ ...fetched, version: 2, status: 'claimed' })
    const fresh = makeRequest()
    remember(fresh)
    const merged = since([fetched], started)
    expect(merged.find((r) => r.id === fetched.id)?.status).toBe('claimed')
    expect(merged.some((r) => r.id === fresh.id)).toBe(true)
  })
})

describe('reviewOrder', () => {
  it('puts the most urgent first, then the longest waiting', () => {
    const old = makeRequest({ urgency: 'high', created_at: '2026-12-14T08:00:00Z' })
    const recent = makeRequest({ urgency: 'high', created_at: '2026-12-14T09:00:00Z' })
    const critical = makeRequest({ urgency: 'critical', created_at: '2026-12-14T09:30:00Z' })
    expect([recent, old, critical].sort(reviewOrder)).toEqual([critical, old, recent])
  })
})

describe('applyFilters', () => {
  const rows = [
    makeRequest({ status: 'open', urgency: 'critical', area: 'Velachery', need_types: ['rescue'] }),
    makeRequest({ status: 'resolved', area: 'Adyar' }),
    makeRequest({
      status: 'needs_review',
      area: 'Adyar',
      description: 'boat needed',
      created_at: '2026-12-14T11:00:00Z',
    }),
  ]

  it('shows what is still active by default, newest first', () => {
    expect(applyFilters(rows, none).map((r) => r.status)).toEqual(['needs_review', 'open'])
  })

  it('shows everything on request, or one status', () => {
    expect(applyFilters(rows, { ...none, status: 'all' })).toHaveLength(3)
    expect(applyFilters(rows, { ...none, status: 'resolved' })).toHaveLength(1)
  })

  it('combines urgency, need and text', () => {
    expect(applyFilters(rows, { ...none, urgency: 'critical' })).toHaveLength(1)
    expect(applyFilters(rows, { ...none, need: 'rescue' })).toHaveLength(1)
    expect(applyFilters(rows, { ...none, q: 'BOAT' })).toHaveLength(1)
    expect(applyFilters(rows, { ...none, q: 'adyar', status: 'all' })).toHaveLength(2)
  })
})
