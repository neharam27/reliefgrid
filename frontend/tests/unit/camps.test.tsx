import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { campAlerts, newlyLow } from '@/features/coordinator/campAlerts'
import { SEND_AFTER_MS, clampOccupancy, useOccupancy } from '@/features/camps/useOccupancy'
import type { Camp } from '@/lib/api/types'

const camp = (patch: Partial<Camp> = {}): Camp =>
  ({
    id: 'c1',
    name: 'Velachery School',
    capacity: 100,
    occupancy: 40,
    free: 60,
    is_open: true,
    over_capacity: false,
    low_items: [],
    ...patch,
  }) as Camp

describe('camp alerts', () => {
  it('says nothing about a camp it has not seen before', () => {
    expect(campAlerts(undefined, camp({ occupancy: 100, free: 0 }))).toEqual([])
  })

  it('says nothing while a camp stays where it was', () => {
    expect(campAlerts(camp(), camp({ occupancy: 45, free: 55 }))).toEqual([])
    const full = camp({ occupancy: 100, free: 0 })
    expect(campAlerts(full, full)).toEqual([])
  })

  it('warns once when a camp passes 85% of its places', () => {
    const before = camp({ occupancy: 80, free: 20 })
    expect(campAlerts(before, camp({ occupancy: 86, free: 14 }))).toEqual(['nearlyFull'])
    // Already past the line: more people in does not repeat it.
    expect(
      campAlerts(camp({ occupancy: 86, free: 14 }), camp({ occupancy: 90, free: 10 })),
    ).toEqual([])
  })

  it('warns when the last place is taken', () => {
    const alerts = campAlerts(camp({ occupancy: 99, free: 1 }), camp({ occupancy: 100, free: 0 }))
    expect(alerts).toContain('full')
  })

  it('warns when there are more people than beds', () => {
    const alerts = campAlerts(
      camp({ occupancy: 100, free: 0 }),
      camp({ occupancy: 110, free: 0, over_capacity: true }),
    )
    expect(alerts).toEqual(['overCapacity'])
  })

  it('names only the items that have just run low', () => {
    const before = camp({ low_items: ['blankets'] })
    const after = camp({ low_items: ['blankets', 'water_litres'] })
    expect(campAlerts(before, after)).toEqual(['lowStock'])
    expect(newlyLow(before, after)).toEqual(['water_litres'])
    expect(campAlerts(after, after)).toEqual([])
  })

  it('warns when a camp closes, not when it was already closed', () => {
    expect(campAlerts(camp(), camp({ is_open: false }))).toEqual(['closed'])
    const closed = camp({ is_open: false })
    expect(campAlerts(closed, closed)).toEqual([])
  })
})

describe('the occupancy stepper', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())

  it('keeps the number inside 0 and the limit', () => {
    expect(clampOccupancy(-3, 120)).toBe(0)
    expect(clampOccupancy(500, 120)).toBe(120)
    expect(clampOccupancy(7, 120)).toBe(7)
  })

  it('shows each press at once and sends one change for a run of presses', async () => {
    const send = vi.fn().mockResolvedValue(undefined)
    const { result } = renderHook(() => useOccupancy({ occupancy: 10, max: 120, send }))
    act(() => {
      result.current.step(1)
      result.current.step(1)
      result.current.step(1)
    })
    expect(result.current.shown).toBe(13)
    expect(send).not.toHaveBeenCalled()
    await act(async () => {
      await vi.advanceTimersByTimeAsync(SEND_AFTER_MS + 10)
    })
    expect(send).toHaveBeenCalledTimes(1)
    expect(send).toHaveBeenCalledWith(3)
  })

  it('does not go below 0 or above the limit', () => {
    const send = vi.fn().mockResolvedValue(undefined)
    const { result } = renderHook(() => useOccupancy({ occupancy: 1, max: 2, send }))
    act(() => {
      result.current.step(-1)
      result.current.step(-1)
    })
    expect(result.current.shown).toBe(0)
    act(() => {
      result.current.step(1)
      result.current.step(1)
      result.current.step(1)
    })
    expect(result.current.shown).toBe(2)
  })

  it('reports a change the server refused', async () => {
    const send = vi.fn().mockRejectedValue(new Error('No room'))
    const { result } = renderHook(() => useOccupancy({ occupancy: 10, max: 120, send }))
    act(() => result.current.step(1))
    await act(async () => {
      await vi.advanceTimersByTimeAsync(SEND_AFTER_MS + 10)
    })
    expect(result.current.failed?.message).toBe('No room')
  })
})
