import { QueryClient } from '@tanstack/react-query'
import { beforeEach, describe, expect, it } from 'vitest'
import { applyEvent, liveUrl } from '@/features/coordinator/live'
import { keys } from '@/features/coordinator/queries'
import { TICKER_LENGTH, useDashboard } from '@/features/coordinator/state'
import { describe as describeItem } from '@/features/coordinator/Ticker'
import type { HelpRequest, Stats } from '@/lib/api/types'
import { makeRequest } from '../factories'

let client: QueryClient
const board = () => client.getQueryData<HelpRequest[]>(keys.board) ?? []

beforeEach(() => {
  client = new QueryClient()
  useDashboard.setState({ ticker: [] })
})

describe('applyEvent', () => {
  it('adds a new request to the board and the ticker', () => {
    client.setQueryData(keys.board, [])
    const request = makeRequest({ urgency: 'critical' })
    applyEvent(client, { id: 'e1', type: 'request.created', data: request })
    expect(board()).toEqual([request])
    expect(useDashboard.getState().ticker.map((t) => t.what)).toEqual(['new'])
  })

  it('replaces a request that changed, and announces a claim', () => {
    const request = makeRequest()
    client.setQueryData(keys.board, [request])
    applyEvent(client, {
      id: 'e2',
      type: 'request.claimed',
      data: { ...request, version: 2, status: 'claimed' },
    })
    expect(board()).toHaveLength(1)
    expect(board()[0]?.status).toBe('claimed')
    expect(useDashboard.getState().ticker[0]?.what).toBe('claimed')
  })

  it('does not announce an edit', () => {
    const request = makeRequest()
    client.setQueryData(keys.board, [request])
    applyEvent(client, {
      id: 'e3',
      type: 'request.updated',
      data: { ...request, version: 2, area: 'Adyar' },
    })
    expect(useDashboard.getState().ticker).toEqual([])
    expect(board()[0]?.area).toBe('Adyar')
  })

  it('keeps only the newest thirty items', () => {
    client.setQueryData(keys.board, [])
    for (let i = 0; i < TICKER_LENGTH + 5; i += 1) {
      applyEvent(client, { id: `n${i}`, type: 'request.created', data: makeRequest() })
    }
    expect(useDashboard.getState().ticker).toHaveLength(TICKER_LENGTH)
    expect(useDashboard.getState().ticker[0]?.key).toBe(`n${TICKER_LENGTH + 4}`)
  })

  it('updates the counters from a stats tick', () => {
    const stats = { counters: { open: 1 }, hourly: [] } as unknown as Stats
    client.setQueryData(keys.stats, stats)
    applyEvent(client, { type: 'stats.tick', data: { open: 9 } })
    expect(client.getQueryData<Stats>(keys.stats)?.counters.open).toBe(9)
  })
})

describe('ticker text', () => {
  it('reads like the control room feed', () => {
    const request = makeRequest({
      area: 'Velachery',
      need_types: ['rescue'],
      people_count: 3,
      vulnerable: ['elderly'],
    })
    expect(describeItem({ key: 'k', what: 'new', at: request.created_at, request })).toBe(
      'Velachery · Rescue · 3 people incl. elderly',
    )
  })
})

describe('liveUrl', () => {
  it('uses the page origin and the right scheme, and nothing when signed out', () => {
    expect(liveUrl(null)).toBeNull()
    expect(liveUrl('a b', { protocol: 'https:', host: 'x.org' } as Location)).toBe(
      'wss://x.org/api/v1/ws?token=a%20b',
    )
    expect(liveUrl('t', { protocol: 'http:', host: 'localhost:5173' } as Location)).toBe(
      'ws://localhost:5173/api/v1/ws?token=t',
    )
  })
})
