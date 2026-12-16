import { describe, expect, it } from 'vitest'
import {
  canMerge,
  circlePolygon,
  duplicateLinks,
  similarityPercent,
  timeDelta,
} from '@/features/coordinator/cluster'
import { makeRequest } from '../factories'

describe('circlePolygon', () => {
  it('closes the ring and keeps every point the radius from the centre', () => {
    const { coordinates } = circlePolygon(13.0, 80.2, 500)
    const ring = coordinates[0] ?? []
    expect(ring[0]).toEqual(ring[ring.length - 1])
    for (const [lng, lat] of ring) {
      const dy = (lat - 13.0) * 111_195
      const dx = (lng - 80.2) * 111_195 * Math.cos((13.0 * Math.PI) / 180)
      expect(Math.hypot(dx, dy)).toBeGreaterThan(495)
      expect(Math.hypot(dx, dy)).toBeLessThan(505)
    }
  })
})

describe('timeDelta', () => {
  const base = '2026-12-14T10:00:00Z'
  it.each([
    ['2026-12-14T10:00:20Z', 'same time'],
    ['2026-12-14T10:04:00Z', '+4 min'],
    ['2026-12-14T11:05:00Z', '+1 h 05 min'],
    ['2026-12-14T09:58:00Z', '−2 min'],
  ])('reads %s as %s', (when, expected) => {
    expect(timeDelta(base, when)).toBe(expected)
  })
})

describe('similarityPercent', () => {
  it('rounds, and shows a dash when there is nothing to compare', () => {
    expect(similarityPercent(0.9149)).toBe('91%')
    expect(similarityPercent(null)).toBe('–')
  })
})

describe('canMerge', () => {
  const member = { id: 'x', area: null, summary_en: null, created_at: '' }
  it('offers unfinished duplicates only', () => {
    expect(canMerge({ ...member, is_primary: false, status: 'needs_review' })).toBe(true)
    expect(canMerge({ ...member, is_primary: false, status: 'open' })).toBe(true)
    expect(canMerge({ ...member, is_primary: true, status: 'open' })).toBe(false)
    expect(canMerge({ ...member, is_primary: false, status: 'claimed' })).toBe(false)
    expect(canMerge({ ...member, is_primary: false, status: 'merged' })).toBe(false)
  })
})

describe('duplicateLinks', () => {
  it('joins each duplicate to its primary and counts the cluster', () => {
    const primary = makeRequest({ cluster_id: 'c1', is_primary: true, lat: 13, lng: 80.2 })
    const a = makeRequest({
      cluster_id: 'c1',
      is_primary: false,
      status: 'needs_review',
      lat: 13.001,
      lng: 80.2,
    })
    const b = makeRequest({
      cluster_id: 'c1',
      is_primary: false,
      status: 'needs_review',
      lat: 13,
      lng: 80.201,
    })
    const alone = makeRequest({ cluster_id: null })
    const { lines, heads } = duplicateLinks([primary, a, b, alone])
    expect(lines.features).toHaveLength(2)
    expect(lines.features[0]?.geometry.coordinates[0]).toEqual([80.2, 13])
    expect(heads.features).toHaveLength(1)
    expect(heads.features[0]?.properties.count).toBe(3)
  })

  it('ignores merged members, finished requests and clusters with no primary on the board', () => {
    const primary = makeRequest({ cluster_id: 'c1', is_primary: true })
    const merged = makeRequest({ cluster_id: 'c1', is_primary: false, status: 'merged' })
    expect(duplicateLinks([primary, merged]).lines.features).toHaveLength(0)
    const orphan = makeRequest({ cluster_id: 'c2', is_primary: false, status: 'needs_review' })
    expect(duplicateLinks([orphan]).heads.features).toHaveLength(0)
  })
})
