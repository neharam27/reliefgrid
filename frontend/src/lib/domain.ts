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

export const URGENCY = {
  critical: { label: 'Critical', icon: Siren, color: '#ef4444', rank: 3 },
  high: { label: 'High', icon: AlertTriangle, color: '#f97316', rank: 2 },
  medium: { label: 'Medium', icon: Clock, color: '#eab308', rank: 1 },
  low: { label: 'Low', icon: Info, color: '#22c55e', rank: 0 },
} as const

export type Urgency = keyof typeof URGENCY

export const STATUS_LABEL = {
  needs_review: 'Needs review',
  open: 'Open',
  claimed: 'Claimed',
  en_route: 'En route',
  on_site: 'On site',
  resolved: 'Resolved',
  unreachable: 'Unreachable',
  rejected: 'Rejected',
  merged: 'Merged',
} as const

export type Status = keyof typeof STATUS_LABEL

export const NEEDS: Record<string, { label: string; icon: LucideIcon }> = {
  rescue: { label: 'Rescue', icon: LifeBuoy },
  food: { label: 'Food', icon: Utensils },
  water: { label: 'Water', icon: Droplets },
  medical: { label: 'Medical', icon: Cross },
  shelter: { label: 'Shelter', icon: Home },
  evacuation: { label: 'Evacuation', icon: Truck },
}

export const VULNERABLE: Record<string, string> = {
  elderly: 'Elderly',
  child: 'Child',
  pregnant: 'Pregnant',
  disabled: 'Disabled',
}

export const WATER_LEVEL: Record<string, string> = {
  none: 'No water',
  ankle: 'Ankle deep',
  knee: 'Knee deep',
  waist: 'Waist deep',
  chest: 'Chest deep',
  above_head: 'Above head',
}
