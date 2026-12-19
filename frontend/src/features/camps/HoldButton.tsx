import { useEffect, useRef, type ReactNode } from 'react'
import { cn } from '@/lib/cn'

const FIRST_REPEAT_MS = 450
const REPEAT_MS = 110

/** A button that repeats while it is held: pointer or touch. A key press counts once. */
export function HoldButton({
  onStep,
  disabled,
  label,
  className,
  children,
}: {
  onStep: () => void
  disabled?: boolean
  label: string
  className?: string
  children: ReactNode
}) {
  const wait = useRef<ReturnType<typeof setTimeout>>()
  const repeat = useRef<ReturnType<typeof setInterval>>()
  const step = useRef(onStep)
  step.current = onStep

  const stop = () => {
    clearTimeout(wait.current)
    clearInterval(repeat.current)
  }
  useEffect(() => stop, [])
  useEffect(() => {
    if (disabled) stop()
  }, [disabled])

  return (
    <button
      type="button"
      aria-label={label}
      disabled={disabled}
      onPointerDown={(event) => {
        if (event.button !== 0) return
        step.current()
        wait.current = setTimeout(() => {
          repeat.current = setInterval(() => step.current(), REPEAT_MS)
        }, FIRST_REPEAT_MS)
      }}
      onPointerUp={stop}
      onPointerLeave={stop}
      onPointerCancel={stop}
      onContextMenu={(event) => event.preventDefault()}
      // Pointer presses are handled above. A click with no pointer behind it is the keyboard.
      onClick={(event) => {
        if (event.detail === 0) step.current()
      }}
      className={cn(
        'flex size-20 touch-none items-center justify-center rounded-full border-2 border-accent bg-elev text-accent select-none',
        'active:bg-accent active:text-accent-ink disabled:border-line disabled:text-dim',
        className,
      )}
    >
      {children}
    </button>
  )
}
