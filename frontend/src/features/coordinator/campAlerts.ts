import type { Camp } from '@/lib/api/types'

/** At this share of beds a camp is "nearly full", as on the public status page. */
export const NEARLY_FULL = 0.85

export type CampAlert = 'nearlyFull' | 'full' | 'overCapacity' | 'lowStock' | 'closed'

const share = (camp: Camp) => (camp.capacity ? camp.occupancy / camp.capacity : 0)

/**
 * What is newly worth a coordinator's attention. Only a change across a line counts, so a camp
 * that stays full does not raise the same alert at every update.
 */
export function campAlerts(before: Camp | undefined, after: Camp): CampAlert[] {
  if (!before) return []
  const alerts: CampAlert[] = []
  if (after.is_open && share(before) < NEARLY_FULL && share(after) >= NEARLY_FULL && after.free > 0)
    alerts.push('nearlyFull')
  if (after.is_open && before.free > 0 && after.free === 0) alerts.push('full')
  if (after.occupancy > after.capacity && before.occupancy <= before.capacity)
    alerts.push('overCapacity')
  if (after.low_items.some((item) => !before.low_items.includes(item))) alerts.push('lowStock')
  if (before.is_open && !after.is_open) alerts.push('closed')
  return alerts
}

/** Items that have just run low, for the message. */
export const newlyLow = (before: Camp, after: Camp) =>
  after.low_items.filter((item) => !before.low_items.includes(item))
