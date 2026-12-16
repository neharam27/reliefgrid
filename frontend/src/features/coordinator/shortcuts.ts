import { useEffect } from 'react'

/** True when the keystroke is meant for a form control, not for the dashboard. */
export function isTyping(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false
  return target.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName)
}

export type Key = 'j' | 'k' | 'a' | 'r' | 'e' | 'm' | '?' | 'Escape'
const KEYS: readonly string[] = ['j', 'k', 'a', 'r', 'e', 'm', '?', 'Escape']

/** Single-key shortcuts for triage. Ctrl or Cmd + K is handled separately. */
export function useKeys(handler: (key: Key) => void, paused: boolean): void {
  useEffect(() => {
    const listen = (event: KeyboardEvent) => {
      if (paused || event.ctrlKey || event.metaKey || event.altKey) return
      if (!KEYS.includes(event.key) || isTyping(event.target)) return
      event.preventDefault()
      handler(event.key as Key)
    }
    window.addEventListener('keydown', listen)
    return () => window.removeEventListener('keydown', listen)
  }, [handler, paused])
}
