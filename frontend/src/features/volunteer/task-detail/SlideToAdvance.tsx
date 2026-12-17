import { ChevronsRight } from 'lucide-react'
import { useRef, useState, type PointerEvent } from 'react'

const THUMB = 56
const DONE_AT = 0.9

/**
 * A status change that a brush of the screen cannot make: the thumb must be dragged across.
 * A keyboard or screen reader activates the thumb like any button.
 */
export function SlideToAdvance({ label, onDone }: { label: string; onDone: () => void }) {
  const track = useRef<HTMLDivElement>(null)
  const from = useRef<number | null>(null)
  const [offset, setOffset] = useState(0)

  const room = () => (track.current?.clientWidth ?? 0) - THUMB - 8

  const move = (event: PointerEvent) => {
    if (from.current === null) return
    setOffset(Math.min(room(), Math.max(0, event.clientX - from.current)))
  }

  const release = (event: PointerEvent) => {
    if (from.current === null) return
    const reached = event.clientX - from.current
    from.current = null
    setOffset(0)
    if (event.type === 'pointerup' && room() > 0 && reached >= room() * DONE_AT) onDone()
  }

  return (
    <div
      ref={track}
      className="relative h-16 rounded-full border border-accent/50 bg-accent/10 p-1 select-none"
    >
      <span
        aria-hidden
        className="pointer-events-none absolute inset-0 flex items-center justify-center pl-12 font-semibold text-accent"
      >
        {label}
      </span>
      <button
        type="button"
        aria-label={label}
        data-testid="slide-thumb"
        className="relative flex size-14 touch-none items-center justify-center rounded-full bg-accent text-accent-ink shadow"
        style={{ transform: `translateX(${offset}px)` }}
        onPointerDown={(event) => {
          event.currentTarget.setPointerCapture(event.pointerId)
          from.current = event.clientX
        }}
        onPointerMove={move}
        onPointerUp={release}
        onPointerCancel={release}
        // detail is 0 only for a click that did not come from a pointer.
        onClick={(event) => event.detail === 0 && onDone()}
      >
        <ChevronsRight aria-hidden className="size-6" />
      </button>
    </div>
  )
}
