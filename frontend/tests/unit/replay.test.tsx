import { QueryClient } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { applyEvent } from '@/features/coordinator/live'
import { keys } from '@/features/coordinator/queries'
import { replayKey, useReplayUi } from '@/features/coordinator/replay/queries'
import { areaPath, clock, ReplayBar } from '@/features/coordinator/replay/ReplayBar'
import { requestReplay, takeReplayRequest } from '@/features/coordinator/replay/request'
import type { ReplayStatus, Volunteer } from '@/lib/api/types'

const status = (over: Partial<ReplayStatus> = {}): ReplayStatus => ({
  state: 'running',
  run_id: 'night1',
  seed: 1,
  count: 600,
  speed: 120,
  started_at: '2026-01-01T00:00:00Z',
  sim_seconds: 2 * 3600 + 35 * 60,
  duration_seconds: 6 * 3600,
  sent: 181,
  failed: 0,
  approved: 28,
  claimed: 46,
  resolved: 23,
  curve: [2, 5, 9, 4],
  rain: [8, 20, 60, 12],
  ...over,
})

beforeEach(() => useReplayUi.setState({ watched: null, reported: null }))

describe('live replay reports', () => {
  it('refreshes everything on the first report of a night, then only the hourly figures', () => {
    const client = new QueryClient()
    const refresh = vi.spyOn(client, 'invalidateQueries')
    client.setQueryData(replayKey, status({ sent: 0 }))

    applyEvent(client, { type: 'replay.progress', data: status({ sent: 1 }) })
    expect(refresh).toHaveBeenCalledTimes(1)

    const { curve, rain, ...report } = status({ sent: 9 })
    applyEvent(client, { type: 'replay.progress', data: report })
    // The hourly figures are not pushed live, so one report in a few seconds refreshes them.
    expect(refresh).toHaveBeenCalledTimes(2)
    expect(refresh).toHaveBeenLastCalledWith({ queryKey: keys.stats })
    applyEvent(client, { type: 'replay.progress', data: { ...report, sent: 10 } })
    expect(refresh).toHaveBeenCalledTimes(2)
    // Reports leave the curve out; the screen keeps the one it has.
    expect(client.getQueryData(replayKey)).toMatchObject({ sent: 10, curve, rain })
  })

  it('moves a volunteer, and drops one who goes off duty', () => {
    const client = new QueryClient()
    const volunteer = { id: 'v1', name: 'Asha', lat: 13, lng: 80.2 } as Volunteer
    client.setQueryData(keys.volunteers, [volunteer])
    const move = (data: object) => applyEvent(client, { type: 'volunteer.moved', data })

    move({ id: 'v1', lat: 13.01, lng: 80.21, is_available: true })
    expect(client.getQueryData<Volunteer[]>(keys.volunteers)?.[0]).toMatchObject({
      name: 'Asha',
      lat: 13.01,
      lng: 80.21,
    })
    move({ id: 'v1', lat: null, lng: null, is_available: false })
    expect(client.getQueryData(keys.volunteers)).toEqual([])
  })
})

describe('the timeline', () => {
  const bar = (over: Partial<ReplayStatus> = {}) =>
    render(<ReplayBar status={status(over)} onStop={vi.fn()} onAgain={vi.fn()} starting={false} />)

  it('reads the simulated time as a clock', () => {
    expect([clock(0), clock(9300), clock(21_599), clock(21_600)]).toEqual([
      '00:00',
      '02:35',
      '05:59',
      '06:00',
    ])
  })

  it('draws one point per bucket, the busiest nearly to the top', () => {
    expect(areaPath([0, 4])).toBe('M0,100 L0.5,100 L1.5,4 L2,100 Z')
    expect(areaPath([0, 0])).toContain('L0.5,100')
  })

  it('shows a night that is under way, with its counts', () => {
    bar()
    expect(screen.getByText('02:35')).toBeInTheDocument()
    expect(screen.getByText('181 of 600 messages')).toBeInTheDocument()
    expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '43')
    expect(screen.getByRole('img', { name: /Busiest at 03:00, with 9/ })).toBeInTheDocument()
  })

  it('reads out a bucket with the arrow keys', async () => {
    bar()
    screen.getByRole('img').focus()
    await userEvent.keyboard('{ArrowRight}')
    expect(screen.getByRole('status')).toHaveTextContent(
      '03:00 · 9 messages in 5 minutes · rain 60 mm/h',
    )
  })

  it('stays out of the way for a night that ended before this page opened', () => {
    bar({ state: 'finished' })
    expect(screen.queryByTestId('replay-bar')).not.toBeInTheDocument()
  })

  it('can be closed once the night it showed has ended', async () => {
    useReplayUi.setState({ watched: 'night1' })
    bar({ state: 'finished' })
    await userEvent.click(screen.getByRole('button', { name: 'Close the replay timeline' }))
    expect(screen.queryByTestId('replay-bar')).not.toBeInTheDocument()
  })
})

describe('a replay asked for from the landing page', () => {
  it('is taken once, and only while fresh', () => {
    requestReplay()
    expect(takeReplayRequest()).toBe(true)
    expect(takeReplayRequest()).toBe(false)

    vi.useFakeTimers()
    requestReplay()
    vi.advanceTimersByTime(2 * 60_000)
    expect(takeReplayRequest()).toBe(false)
    vi.useRealTimers()
  })
})
