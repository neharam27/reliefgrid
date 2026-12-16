import { Dialog } from '@/components/ui/dialog'

export const SHORTCUTS: [string, string][] = [
  ['Ctrl or Cmd + K', 'Command palette'],
  ['J / K', 'Next / previous request in the review queue'],
  ['A', 'Approve the selected request'],
  ['R', 'Reject the selected request'],
  ['E', 'Edit the selected request'],
  ['M', 'Merge the selected duplicate into its primary report'],
  ['Esc', 'Close the details'],
  ['?', 'This help'],
]

export function ShortcutHelp({ open, onClose }: { open: boolean; onClose: () => void }) {
  return (
    <Dialog open={open} onClose={onClose} title="Keyboard shortcuts">
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-sm">
        {SHORTCUTS.map(([keys, what]) => (
          <div key={keys} className="contents">
            <dt>
              <kbd className="num rounded border border-line px-1.5 py-0.5 text-xs">{keys}</kbd>
            </dt>
            <dd>{what}</dd>
          </div>
        ))}
      </dl>
    </Dialog>
  )
}
