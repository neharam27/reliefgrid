import { Languages } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { LANGUAGES, setLanguage, type Language } from '@/lib/i18n'
import { cn } from '@/lib/cn'

/** Two buttons rather than a menu: one tap, and each says its own name in its own script. */
export function LanguageToggle({ className }: { className?: string }) {
  const { t, i18n } = useTranslation()
  return (
    <div
      role="group"
      aria-label={t('common.language')}
      className={cn('inline-flex items-center gap-1 text-xs', className)}
    >
      <Languages aria-hidden className="size-4 text-dim" />
      {(Object.keys(LANGUAGES) as Language[]).map((code) => (
        <button
          key={code}
          type="button"
          lang={code}
          aria-pressed={i18n.language === code}
          onClick={() => setLanguage(code)}
          className={cn(
            'min-h-8 rounded-control px-2 py-1 font-medium',
            i18n.language === code ? 'bg-accent text-accent-ink' : 'text-dim hover:bg-accent/10',
          )}
        >
          {LANGUAGES[code]}
        </button>
      ))}
    </div>
  )
}
