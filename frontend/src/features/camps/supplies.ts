import i18n from '@/lib/i18n'

/** `water_litres` reads "Water (litres)" or its Tamil name; an item nobody has named reads as words. */
export function supplyName(key: string): string {
  const words = key.replace(/_/g, ' ')
  return i18n.t(`supply.${key}`, { defaultValue: words.charAt(0).toUpperCase() + words.slice(1) })
}

/** The stored form of an item's name, the same as the server makes it. */
export const itemKey = (name: string) =>
  name
    .normalize('NFC')
    .replace(/\u200c|\u200d/g, '')
    .replace(/\u2019/g, "'")
    .toLowerCase()
    .trim()
    .split(/\s+/)
    .join('_')

// Any script: Tamil vowel signs are combining marks (\p{M}), so letters alone are not enough.
const ITEM_KEY = /^[\p{L}\p{N}][\p{L}\p{M}\p{N}_\-().&'/%+,]*$/u

export const validItemKey = (key: string) => [...key].length <= 40 && ITEM_KEY.test(key)
