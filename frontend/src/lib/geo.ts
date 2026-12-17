import type { HelpRequest } from '@/lib/api/types'
import { URGENCY } from '@/lib/domain'

export interface Point {
  lat: number
  lng: number
}

/** Great-circle distance in metres. */
export function distanceMetres(a: Point, b: Point): number {
  const rad = Math.PI / 180
  const h =
    Math.sin(((b.lat - a.lat) * rad) / 2) ** 2 +
    Math.cos(a.lat * rad) * Math.cos(b.lat * rad) * Math.sin(((b.lng - a.lng) * rad) / 2) ** 2
  return 12_742_000 * Math.asin(Math.sqrt(h))
}

export const pointOf = (place: { lat?: number | null; lng?: number | null }): Point | null =>
  place.lat == null || place.lng == null ? null : { lat: place.lat, lng: place.lng }

export function distanceTo(
  here: Point | null,
  place: { lat?: number | null; lng?: number | null },
) {
  const there = pointOf(place)
  return here && there ? distanceMetres(here, there) : null
}

/** Most urgent first, then closest. */
export function byPriority(tasks: HelpRequest[], here: Point | null): HelpRequest[] {
  const far = (task: HelpRequest) => distanceTo(here, task) ?? Number.POSITIVE_INFINITY
  return [...tasks].sort(
    (a, b) => URGENCY[b.urgency].rank - URGENCY[a.urgency].rank || far(a) - far(b),
  )
}
