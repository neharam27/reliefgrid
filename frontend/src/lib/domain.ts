/** The vocabulary shared by every screen: what each value is called and how it looks. */
import {
  AlertTriangle,
  Clock,
  Cross,
  Droplets,
  Home,
  Info,
  LifeBuoy,
  Siren,
  Truck,
  Utensils,
  type LucideIcon,
} from 'lucide-react'
import i18n from './i18n'

/** A name that is looked up each time it is read, so it follows the language. */
const named = <T extends object>(base: T, key: string) =>
  Object.defineProperty(base, 'label', {
    enumerable: true,
    get: () => i18n.t(key),
  }) as T & { readonly label: string }

export const URGENCY = {
  critical: named({ icon: Siren, color: '#ef4444', rank: 3 }, 'urgency.critical'),
  high: named({ icon: AlertTriangle, color: '#f97316', rank: 2 }, 'urgency.high'),
  medium: named({ icon: Clock, color: '#eab308', rank: 1 }, 'urgency.medium'),
  low: named({ icon: Info, color: '#22c55e', rank: 0 }, 'urgency.low'),
}

export type Urgency = keyof typeof URGENCY

const STATUSES = [
  'needs_review',
  'open',
  'claimed',
  'en_route',
  'on_site',
  'resolved',
  'unreachable',
  'rejected',
  'merged',
] as const

export type Status = (typeof STATUSES)[number]

function labels(prefix: string, keys: readonly string[]): Record<string, string> {
  const result: Record<string, string> = {}
  for (const key of keys) {
    Object.defineProperty(result, key, {
      enumerable: true,
      get: () => i18n.t(`${prefix}.${key}`),
    })
  }
  return result
}

/** `STATUS_LABEL.open` is "Open" or its Tamil name, whichever language is on. */
export const STATUS_LABEL = labels('status', STATUSES) as Record<Status, string>

const NEED_ICONS: Record<string, LucideIcon> = {
  rescue: LifeBuoy,
  food: Utensils,
  water: Droplets,
  medical: Cross,
  shelter: Home,
  evacuation: Truck,
}

export const NEEDS: Record<string, { readonly label: string; icon: LucideIcon }> = {}
for (const [key, icon] of Object.entries(NEED_ICONS)) {
  NEEDS[key] = named({ icon }, `need.${key}`)
}

export const VULNERABLE = labels('vulnerable', ['elderly', 'child', 'pregnant', 'disabled'])

export const WATER_LEVEL = labels('water', [
  'none',
  'ankle',
  'knee',
  'waist',
  'chest',
  'above_head',
])
