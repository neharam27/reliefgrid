import { useTranslation } from 'react-i18next'
import { Dialog } from '@/components/ui/dialog'

/** The keys, and the translation key of what each does. */
export const SHORTCUTS: [string, string][] = [
  ['Ctrl or Cmd + K', 'shortcuts.palette'],
  ['J / K', 'shortcuts.next'],
  ['A', 'shortcuts.approve'],
  ['R', 'shortcuts.reject'],
  ['E', 'shortcuts.edit'],
  ['M', 'shortcuts.merge'],
  ['Esc', 'shortcuts.close'],
  ['?', 'shortcuts.help'],
]

export function ShortcutHelp({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { t } = useTranslation()
  return (
    <Dialog open={open} onClose={onClose} title={t('shortcuts.title')}>
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-sm">
        {SHORTCUTS.map(([keys, what]) => (
          <div key={keys} className="contents">
            <dt>
              <kbd className="num rounded border border-line px-1.5 py-0.5 text-xs">{keys}</kbd>
            </dt>
            <dd>{t(what)}</dd>
          </div>
        ))}
      </dl>
    </Dialog>
  )
}
