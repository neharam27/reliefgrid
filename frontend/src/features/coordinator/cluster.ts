/** Helpers for duplicate clusters: geometry, labels and what may be merged. */
import type { ClusterMember, HelpRequest } from '@/lib/api/types'
import { isActive } from './board'

export const DUPLICATE_RADIUS_M = 500
const EARTH_M = 6_371_000

/** A circle on the ground as a closed polygon, for drawing the 500 m reach of a cluster. */
export function circlePolygon(lat: number, lng: number, radiusM: number, steps = 64) {
  const dLat = (radiusM / EARTH_M) * (180 / Math.PI)
  const dLng = dLat / Math.cos((lat * Math.PI) / 180)
  const ring: [number, number][] = []
  for (let i = 0; i <= steps; i += 1) {
    const angle = (i / steps) * 2 * Math.PI
    ring.push([lng + dLng * Math.cos(angle), lat + dLat * Math.sin(angle)])
  }
  return { type: 'Polygon' as const, coordinates: [ring] }
}

/** How much later (or earlier) a report came than the primary: "+4 min", "+1 h 05 min". */
export function timeDelta(fromIso: string, toIso: string): string {
  const minutes = Math.round((new Date(toIso).getTime() - new Date(fromIso).getTime()) / 60_000)
  if (minutes === 0) return 'same time'
  const sign = minutes > 0 ? '+' : '−'
  const abs = Math.abs(minutes)
  if (abs < 60) return `${sign}${abs} min`
  const rest = String(abs % 60).padStart(2, '0')
  return `${sign}${Math.floor(abs / 60)} h ${rest} min`
}

export const similarityPercent = (similarity: number | null | undefined): string =>
  similarity == null ? '–' : `${Math.round(similarity * 100)}%`

/** A report a coordinator may still fold into the primary. */
export const canMerge = (member: ClusterMember): boolean =>
  !member.is_primary && (member.status === 'needs_review' || member.status === 'open')

const located = (r: HelpRequest): r is HelpRequest & { lat: number; lng: number } =>
  r.lat != null && r.lng != null

/**
 * Lines from each primary to its duplicates, and a marker on each primary saying how many
 * reports it stands for, so that a cluster can be seen on the map at a glance.
 */
export function duplicateLinks(board: HelpRequest[]) {
  const byCluster = new Map<string, HelpRequest[]>()
  for (const request of board) {
    if (request.cluster_id && isActive(request) && located(request)) {
      byCluster.set(request.cluster_id, [...(byCluster.get(request.cluster_id) ?? []), request])
    }
  }
  const lines = []
  const heads = []
  for (const [clusterId, members] of byCluster) {
    const primary = members.find((m) => m.is_primary)
    const others = members.filter((m) => !m.is_primary)
    if (!primary || !located(primary) || others.length === 0) continue
    heads.push({
      type: 'Feature' as const,
      geometry: { type: 'Point' as const, coordinates: [primary.lng, primary.lat] },
      properties: { id: primary.id, cluster: clusterId, count: members.length },
    })
    for (const other of others) {
      if (!located(other)) continue
      lines.push({
        type: 'Feature' as const,
        geometry: {
          type: 'LineString' as const,
          coordinates: [
            [primary.lng, primary.lat],
            [other.lng, other.lat],
          ],
        },
        properties: { cluster: clusterId, id: other.id },
      })
    }
  }
  return {
    lines: { type: 'FeatureCollection' as const, features: lines },
    heads: { type: 'FeatureCollection' as const, features: heads },
  }
}
