import { afterEach, describe, expect, it } from 'vitest'
import en from '@/locales/en.json'
import ta from '@/locales/ta.json'
import i18n, { currentLocale, detectLanguage, localeFor, setLanguage } from '@/lib/i18n'
import { formatDistance } from '@/lib/format'
import { URGENCY } from '@/lib/domain'

type Tree = { [key: string]: string | Tree }

/** Every key as `a.b.c`, with its text. */
function flatten(tree: Tree, prefix = ''): Record<string, string> {
  return Object.entries(tree).reduce<Record<string, string>>((all, [key, value]) => {
    const path = prefix ? `${prefix}.${key}` : key
    return typeof value === 'string'
      ? { ...all, [path]: value }
      : { ...all, ...flatten(value, path) }
  }, {})
}

const english = flatten(en as Tree)
const tamil = flatten(ta as Tree)
const placeholders = (text: string) =>
  [...text.matchAll(/{{\s*(\w+)\s*}}/g)].map((m) => m[1]).sort()
const TAMIL_LETTERS = /[\u0B80-\u0BFF]/

describe('the Tamil translation', () => {
  it('has every key that English has', () => {
    const missing = Object.keys(english).filter((key) => !(key in tamil))
    expect(missing).toEqual([])
  })

  it('has no key that English lacks', () => {
    const extra = Object.keys(tamil).filter((key) => !(key in english))
    expect(extra).toEqual([])
  })

  it('has no empty text', () => {
    expect(Object.entries(tamil).filter(([, text]) => text.trim() === '')).toEqual([])
  })

  it('keeps every {{placeholder}} of the English text', () => {
    const wrong = Object.keys(english).filter(
      (key) =>
        key in tamil &&
        placeholders(english[key] ?? '').join() !== placeholders(tamil[key] ?? '').join(),
    )
    expect(wrong).toEqual([])
  })

  it('is Tamil, apart from the names and numbers that stay as they are', () => {
    // Most texts must contain Tamil letters; the few that are only symbols or product names may not.
    const untranslated = Object.keys(tamil).filter(
      (key) =>
        !TAMIL_LETTERS.test(tamil[key] ?? '') && !/^[\W\d_A-Za-z{}]*$/.test(tamil[key] ?? ''),
    )
    expect(untranslated).toEqual([])
    const notTamil = Object.keys(tamil).filter(
      (key) => !TAMIL_LETTERS.test(tamil[key] ?? '') && tamil[key] === english[key],
    )
    // A short allowance for texts that are the same in both languages, such as "Ctrl K".
    expect(notTamil.length).toBeLessThan(20)
  })

  it('has the plural forms Tamil needs for every plural English has', () => {
    const lacking = Object.keys(english)
      .filter((key) => key.endsWith('_one'))
      .filter((key) => !(`${key.slice(0, -4)}_other` in tamil))
    expect(lacking).toEqual([])
  })
})

describe('every word the app asks for exists', () => {
  const sources = import.meta.glob('/src/**/*.{ts,tsx}', {
    query: '?raw',
    import: 'default',
    eager: true,
  }) as Record<string, string>

  const asked = Object.entries(sources).flatMap(([file, code]) =>
    [...code.matchAll(/\bt\(\s*(['`])([\w.${}-]+?)\1/g)].map((m) => ({
      file,
      key: m[2] as string,
    })),
  )

  const known = (key: string) => {
    const base = key.includes('${') ? key.slice(0, key.indexOf('${')) : key
    return key.includes('${')
      ? Object.keys(english).some((k) => k.startsWith(base))
      : key in english ||
          `${key}_one` in english ||
          `${key}_other` in english ||
          `${key}_zero` in english
  }

  it('finds the keys', () => {
    expect(asked.length).toBeGreaterThan(300)
  })

  it('has English text for each', () => {
    expect(asked.filter(({ key }) => !known(key))).toEqual([])
  })
})

describe('choosing a language', () => {
  afterEach(async () => {
    localStorage.clear()
    await i18n.changeLanguage('en')
  })

  it('starts in Tamil for a browser that prefers it', () => {
    expect(detectLanguage(null, ['ta-IN', 'en'])).toBe('ta')
    expect(detectLanguage(null, ['en-GB', 'ta'])).toBe('ta')
  })

  it('starts in English otherwise', () => {
    expect(detectLanguage(null, ['en-IN'])).toBe('en')
    expect(detectLanguage(null, [])).toBe('en')
  })

  it('prefers what the person chose over the browser', () => {
    expect(detectLanguage('en', ['ta-IN'])).toBe('en')
    expect(detectLanguage('ta', ['en-US'])).toBe('ta')
    expect(detectLanguage('klingon', ['en-US'])).toBe('en')
  })

  it('remembers the choice and tells the page and Intl', async () => {
    setLanguage('ta')
    await Promise.resolve()
    expect(localStorage.getItem('rg.lang')).toBe('ta')
    expect(document.documentElement.lang).toBe('ta')
    expect(currentLocale()).toBe('ta-IN')
    expect(URGENCY.critical.label).toBe(tamil['urgency.critical'])
    expect(localeFor('en')).toBe('en-IN')
  })

  it('changes the words that are already built from the tables', async () => {
    expect(formatDistance(1500)).toMatch(/km/)
    setLanguage('ta')
    await Promise.resolve()
    expect(formatDistance(1500)).not.toMatch(/\bkm\b/)
  })
})
