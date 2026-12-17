/** Fetches the map around the volunteer ahead of time, through the service worker's cache. */
import type { Point } from '@/lib/geo'

export const MIN_ZOOM = 12
export const MAX_ZOOM = 16
export const TILE_CAP = 1500
const RADIUS_M = 5000

export interface Tile {
  z: number
  x: number
  y: number
}

const column = (lng: number, z: number) => Math.floor(((lng + 180) / 360) * 2 ** z)

const row = (lat: number, z: number) => {
  const rad = (lat * Math.PI) / 180
  return Math.floor(((1 - Math.asinh(Math.tan(rad)) / Math.PI) / 2) * 2 ** z)
}

/** The tiles covering a square around a point, widest view first so a cap keeps the overview. */
export function planTiles(
  centre: Point,
  { radius = RADIUS_M, minZoom = MIN_ZOOM, maxZoom = MAX_ZOOM, cap = TILE_CAP } = {},
): Tile[] {
  const dLat = radius / 111_320
  const dLng = dLat / Math.cos((centre.lat * Math.PI) / 180)
  const tiles: Tile[] = []
  for (let z = minZoom; z <= maxZoom; z++) {
    for (let x = column(centre.lng - dLng, z); x <= column(centre.lng + dLng, z); x++) {
      for (let y = row(centre.lat + dLat, z); y <= row(centre.lat - dLat, z); y++) {
        if (tiles.length >= cap) return tiles
        tiles.push({ z, x, y })
      }
    }
  }
  return tiles
}

/** The same choice of server MapLibre makes, so the cached address is the one it asks for. */
export const tileUrl = (templates: string[], { z, x, y }: Tile) =>
  (templates[(x + y) % templates.length] ?? '')
    .replace('{z}', String(z))
    .replace('{x}', String(x))
    .replace('{y}', String(y))
    .replace('{ratio}', window.devicePixelRatio > 1 ? '@2x' : '')

interface Source {
  type: string
  url?: string
  tiles?: string[]
  maxzoom?: number
}

interface Style {
  sources?: Record<string, Source>
  layers?: { layout?: Record<string, unknown> }[]
  glyphs?: string
  sprite?: string
}

/** Every address needed to draw this map around a point. */
export async function addressesFor(
  styleUrl: string,
  centre: Point,
  getJson: (url: string) => Promise<unknown>,
): Promise<string[]> {
  const style = (await getJson(styleUrl)) as Style
  const urls: string[] = []
  for (const source of Object.values(style.sources ?? {})) {
    if (source.type !== 'vector' && source.type !== 'raster') continue
    const info = source.url ? ((await getJson(source.url)) as Source) : source
    const templates = info.tiles
    if (!templates?.length) continue
    const maxZoom = Math.min(MAX_ZOOM, info.maxzoom ?? MAX_ZOOM)
    const room = TILE_CAP - urls.length
    urls.push(...planTiles(centre, { maxZoom, cap: room }).map((tile) => tileUrl(templates, tile)))
  }
  if (urls.length === 0) return []

  // Labels and icons: without these the cached tiles draw with no names on them.
  const fonts = new Set<string>()
  for (const layer of style.layers ?? []) {
    const stack = layer.layout?.['text-font']
    if (Array.isArray(stack) && stack.every((f) => typeof f === 'string'))
      fonts.add(stack.join(','))
  }
  for (const stack of fonts) {
    for (const range of ['0-255', '256-511', '2816-3071', '8192-8447']) {
      if (style.glyphs) {
        urls.push(style.glyphs.replace('{fontstack}', stack).replace('{range}', range))
      }
    }
  }
  if (style.sprite) {
    for (const suffix of ['.json', '.png', '@2x.json', '@2x.png']) {
      urls.push(`${style.sprite}${suffix}`)
    }
  }
  return urls
}

/** Six at a time, counting what arrived. Failures are counted too, not retried. */
export async function download(
  urls: string[],
  onProgress: (done: number, failed: number) => void,
  get: (url: string) => Promise<Response> = (url) => fetch(url),
): Promise<void> {
  let next = 0
  let done = 0
  let failed = 0
  const worker = async () => {
    while (next < urls.length) {
      const url = urls[next++] ?? ''
      try {
        const response = await get(url)
        if (!response.ok) failed++
        else await response.arrayBuffer()
      } catch {
        failed++
      }
      onProgress(++done, failed)
    }
  }
  await Promise.all(Array.from({ length: 6 }, worker))
}
