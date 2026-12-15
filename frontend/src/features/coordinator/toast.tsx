import { AnimatePresence, motion } from 'framer-motion'
import { create } from 'zustand'

interface Toast {
  id: number
  message: string
  tone: 'info' | 'error'
}

const useToasts = create<{ toasts: Toast[] }>()(() => ({ toasts: [] }))
let next = 1

export function notify(message: string, tone: Toast['tone'] = 'info'): void {
  const id = next++
  useToasts.setState((s) => ({ toasts: [...s.toasts, { id, message, tone }].slice(-3) }))
  setTimeout(
    () => useToasts.setState((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),
    6000,
  )
}

export function Toasts() {
  const toasts = useToasts((s) => s.toasts)
  return (
    <div
      role="status"
      aria-live="polite"
      className="pointer-events-none fixed right-4 bottom-4 z-[60] flex w-80 flex-col gap-2"
    >
      <AnimatePresence>
        {toasts.map((toast) => (
          <motion.p
            key={toast.id}
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.2 }}
            className={`pointer-events-auto rounded-control border bg-elev px-3 py-2 text-sm shadow-lg ${
              toast.tone === 'error' ? 'border-critical/60' : 'border-line'
            }`}
          >
            {toast.message}
          </motion.p>
        ))}
      </AnimatePresence>
    </div>
  )
}
