import { Moon, Sun } from 'lucide-react'
import { useEffect } from 'react'
import { useTranslation } from 'react-i18next'
import { create } from 'zustand'
import { Button } from '@/components/ui/button'

export type Theme = 'command' | 'field'
type Area = 'coord' | 'field'

const stored = (area: Area) => localStorage.getItem(`rg.theme.${area}`) as Theme | null

interface ThemeState {
  chosen: Partial<Record<Area, Theme>>
  choose: (area: Area, theme: Theme) => void
}

const useThemeStore = create<ThemeState>()((set) => ({
  chosen: { coord: stored('coord') ?? undefined, field: stored('field') ?? undefined },
  choose: (area, theme) => {
    localStorage.setItem(`rg.theme.${area}`, theme)
    set((state) => ({ chosen: { ...state.chosen, [area]: theme } }))
  },
}))

/** The control room is dark by default, the screens used outdoors are light. */
export function useTheme(area: Area): Theme {
  const theme = useThemeStore((s) => s.chosen[area]) ?? (area === 'coord' ? 'command' : 'field')
  useEffect(() => {
    document.documentElement.dataset['theme'] = theme
  }, [theme])
  return theme
}

export function ThemeToggle({ area }: { area: Area }) {
  const { t } = useTranslation()
  const theme = useTheme(area)
  const choose = useThemeStore((s) => s.choose)
  const next = theme === 'command' ? 'field' : 'command'
  const Icon = theme === 'command' ? Sun : Moon
  return (
    <Button
      variant="ghost"
      size="icon"
      onClick={() => choose(area, next)}
      aria-label={theme === 'command' ? t('common.lightTheme') : t('common.darkTheme')}
    >
      <Icon aria-hidden className="size-4" />
    </Button>
  )
}
