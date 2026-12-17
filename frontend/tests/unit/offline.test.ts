import { describe, expect, it, vi } from 'vitest'
import {
  addressesFor,
  download,
  planTiles,
  TILE_CAP,
  tileUrl,
} from '@/features/volunteer/offline/tiles'
import { byPriority, distanceMetres } from '@/lib/geo'
import { MAX_PHOTO_BYTES, withinLimit } from '@/lib/photo'
import { makeRequest } from '../factories'

const VELACHERY = { lat: 12.9756, lng: 80.2207 }

describe('the offline map', () => {
  it('covers zoom 12 to 16 and stays within the cap', () => {
    const tiles = planTiles(VELACHERY)
    expect(new Set(tiles.map((t) => t.z))).toEqual(new Set([12, 13, 14, 15, 16]))
    expect(tiles.length).toBeLessThanOrEqual(TILE_CAP)
    expect(tiles.length).toBeGreaterThan(100)
  })

  it('keeps the wide view when there are too many tiles', () => {
    const tiles = planTiles(VELACHERY, { radius: 40_000, cap: 200 })
    expect(tiles).toHaveLength(200)
    expect(tiles[0]?.z).toBe(12)
  })

  it('contains the tile the volunteer is standing on', () => {
    // Worked out independently for this point at zoom 14.
    expect(planTiles(VELACHERY)).toContainEqual({ z: 14, x: 11842, y: 7598 })
  })

  it('lists tiles, label fonts and icons from the map style', async () => {
    const files: Record<string, unknown> = {
      'https://maps.test/style.json': {
        sources: { base: { type: 'vector', url: 'https://maps.test/tiles.json' } },
        layers: [{ layout: { 'text-font': ['Open Sans'] } }, {}],
        glyphs: 'https://maps.test/fonts/{fontstack}/{range}.pbf',
        sprite: 'https://maps.test/sprite',
      },
      'https://maps.test/tiles.json': {
        tiles: ['https://a.maps.test/{z}/{x}/{y}.pbf'],
        maxzoom: 14,
      },
    }

    const urls = await addressesFor(
      'https://maps.test/style.json',
      VELACHERY,
      async (u) => files[u],
    )

    expect(urls).toContain('https://a.maps.test/14/11842/7598.pbf')
    expect(urls.some((u) => u.includes('/15/'))).toBe(false) // the source stops at 14
    expect(urls).toContain('https://maps.test/fonts/Open Sans/0-255.pbf')
    expect(urls).toContain('https://maps.test/sprite@2x.png')
  })

  it('has nothing to fetch for a map without tiles', async () => {
    const urls = await addressesFor('blank', VELACHERY, async () => ({ sources: {} }))
    expect(urls).toEqual([])
  })

  it('chooses the same server as the map would', () => {
    const servers = ['https://a/{z}/{x}/{y}', 'https://b/{z}/{x}/{y}']
    expect(tileUrl(servers, { z: 1, x: 2, y: 3 })).toBe('https://b/1/2/3')
  })

  it('counts every file, including the ones that fail', async () => {
    const progress = vi.fn()
    const get = async (url: string) => {
      if (url === 'b') throw new Error('offline')
      return new Response('x', { status: url === 'c' ? 404 : 200 })
    }

    await download(['a', 'b', 'c'], progress, get)

    expect(progress).toHaveBeenLastCalledWith(3, 2)
  })
})

describe('order of nearby tasks', () => {
  it('puts the most urgent first, then the closest', () => {
    const near = makeRequest({ urgency: 'high', lat: 12.976, lng: 80.221 })
    const far = makeRequest({ urgency: 'high', lat: 13.05, lng: 80.25 })
    const critical = makeRequest({ urgency: 'critical', lat: 13.1, lng: 80.3 })
    const nowhere = makeRequest({ urgency: 'high', lat: null, lng: null })

    expect(byPriority([nowhere, far, near, critical], VELACHERY)).toEqual([
      critical,
      near,
      far,
      nowhere,
    ])
  })

  it('measures distance on the globe', () => {
    const tambaram = { lat: 12.9249, lng: 80.1 }
    expect(distanceMetres(VELACHERY, tambaram) / 1000).toBeCloseTo(14.2, 0)
  })
})

describe('photo size', () => {
  const sized = (bytes: number) => new Blob([new Uint8Array(bytes)])

  it('stops at the first version that fits', async () => {
    const encode = vi.fn(async (side: number) => sized(side > 1000 ? 500_000 : 200_000))
    const blob = await withinLimit(encode)
    expect(blob.size).toBeLessThanOrEqual(MAX_PHOTO_BYTES)
    expect(encode.mock.calls.at(-1)?.[0]).toBe(800)
  })

  it('returns the smallest tried when nothing fits', async () => {
    const blob = await withinLimit(async (side, quality) => sized(side * 1000 * quality))
    expect(blob.size).toBe(320_000)
  })
})
