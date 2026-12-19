/** English and Tamil. The choice is remembered, and defaults to the browser's language. */
import i18n from 'i18next'
import { initReactI18next } from 'react-i18next'
import en from '@/locales/en.json'
import ta from '@/locales/ta.json'

export const LANGUAGES = { en: 'English', ta: 'தமிழ்' } as const
export type Language = keyof typeof LANGUAGES

export const STORAGE_KEY = 'rg.lang'

const isLanguage = (value: string | null | undefined): value is Language =>
  value === 'en' || value === 'ta'

export function detectLanguage(
  stored: string | null = safeGet(),
  preferred: readonly string[] = typeof navigator === 'undefined' ? [] : navigator.languages,
): Language {
  if (isLanguage(stored)) return stored
  return preferred.some((tag) => tag.toLowerCase().startsWith('ta')) ? 'ta' : 'en'
}

function safeGet(): string | null {
  try {
    return localStorage.getItem(STORAGE_KEY)
  } catch {
    return null // storage can be blocked; the language then lasts until the page closes
  }
}

/** BCP 47 tag for `Intl`: Latin digits, Indian date order. */
export const localeFor = (language: string) => (language === 'ta' ? 'ta-IN' : 'en-IN')

export const currentLocale = () => localeFor(i18n.language)

void i18n.use(initReactI18next).init({
  resources: { en: { translation: en }, ta: { translation: ta } },
  lng: detectLanguage(),
  fallbackLng: 'en',
  interpolation: { escapeValue: false }, // React already escapes
  returnNull: false,
})

const reflect = (language: string) => {
  document.documentElement.lang = language
}
reflect(i18n.language)
i18n.on('languageChanged', reflect)

export function setLanguage(language: Language): void {
  try {
    localStorage.setItem(STORAGE_KEY, language)
  } catch {
    // not remembered, still applied
  }
  void i18n.changeLanguage(language)
}

export default i18n
