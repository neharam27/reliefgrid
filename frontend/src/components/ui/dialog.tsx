import * as Primitive from '@radix-ui/react-dialog'
import { X } from 'lucide-react'
import { useRef, type ReactNode, type RefObject } from 'react'
import { useTranslation } from 'react-i18next'
import { cn } from '@/lib/cn'
import { Button } from './button'

/** A dialog in the middle, or a drawer on the right with `side="right"`. */
export function Dialog({
  open,
  onClose,
  title,
  side,
  fallbackFocus,
  children,
}: {
  open: boolean
  onClose: () => void
  title: string
  side?: 'right'
  /** Where focus goes on closing if the button that opened the dialog is no longer there. */
  fallbackFocus?: RefObject<HTMLElement>
  children: ReactNode
}) {
  const { t } = useTranslation()
  // These dialogs are opened by state, not by a Radix trigger, so Radix does not know where
  // focus came from and would leave a keyboard user at the top of the page.
  const opener = useRef<Element | null>(null)
  return (
    <Primitive.Root open={open} onOpenChange={(next) => !next && onClose()}>
      <Primitive.Portal>
        <Primitive.Overlay className="fixed inset-0 z-40 bg-black/50" />
        <Primitive.Content
          aria-describedby={undefined}
          onOpenAutoFocus={() => {
            opener.current = document.activeElement
          }}
          onCloseAutoFocus={(event) => {
            const before = opener.current
            const target =
              before instanceof HTMLElement && before !== document.body && before.isConnected
                ? before
                : fallbackFocus?.current
            if (!target) return
            event.preventDefault()
            target.focus()
          }}
          className={cn(
            'fixed z-50 flex flex-col overflow-hidden border border-line bg-elev text-ink shadow-2xl',
            side === 'right'
              ? 'top-0 right-0 h-full w-full max-w-md border-y-0 border-r-0'
              : 'top-1/2 left-1/2 max-h-[85vh] w-[min(32rem,calc(100vw-2rem))] -translate-x-1/2 -translate-y-1/2 rounded-panel',
          )}
        >
          <div className="flex items-center justify-between gap-3 border-b border-line px-4 py-3">
            <Primitive.Title className="font-semibold">{title}</Primitive.Title>
            <Primitive.Close asChild>
              <Button variant="ghost" size="icon" aria-label={t('common.close')}>
                <X aria-hidden className="size-4" />
              </Button>
            </Primitive.Close>
          </div>
          <div className="overflow-y-auto p-4">{children}</div>
        </Primitive.Content>
      </Primitive.Portal>
    </Primitive.Root>
  )
}
