import i18n from '@/lib/i18n'

/** `water_litres` reads "Water (litres)" or its Tamil name; an item nobody has named reads as words. */
export function supplyName(key: string): string {
  const words = key.replace(/_/g, ' ')
  return i18n.t(`supply.${key}`, { defaultValue: words.charAt(0).toUpperCase() + words.slice(1) })
}
