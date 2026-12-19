import { useCallback, useEffect, useRef, useState } from 'react'

/** How long the +/- buttons wait for another press before telling the server. */
export const SEND_AFTER_MS = 500

export const clampOccupancy = (value: number, max: number) => Math.min(max, Math.max(0, value))

/**
 * Presses change the number on screen at once. A pause after the last press sends one change
 * for the whole run, as an amount rather than a total, so two phones adding people at the same
 * time both count.
 */
export function useOccupancy({
  occupancy,
  max,
  send,
}: {
  occupancy: number
  max: number
  send: (delta: number) => Promise<unknown>
}) {
  const [pending, setPending] = useState(0)
  const [failed, setFailed] = useState<Error | null>(null)
  const pendingRef = useRef(0)
  const inFlight = useRef(0)
  const timer = useRef<ReturnType<typeof setTimeout>>()
  const latest = useRef({ occupancy, max, send })
  latest.current = { occupancy, max, send }

  const flush = useCallback(async () => {
    if (inFlight.current !== 0 || pendingRef.current === 0) return
    const delta = pendingRef.current
    inFlight.current = delta
    try {
      await latest.current.send(delta)
      setFailed(null)
    } catch (error) {
      setFailed(error as Error)
    } finally {
      pendingRef.current -= delta
      inFlight.current = 0
      setPending(pendingRef.current)
      if (pendingRef.current !== 0) timer.current = setTimeout(() => void flush(), SEND_AFTER_MS)
    }
  }, [])

  const step = useCallback(
    (by: number) => {
      const { occupancy: now, max: limit } = latest.current
      const next = clampOccupancy(now + pendingRef.current + by, limit)
      if (next === now + pendingRef.current) return
      pendingRef.current = next - now
      setPending(pendingRef.current)
      clearTimeout(timer.current)
      timer.current = setTimeout(() => void flush(), SEND_AFTER_MS)
    },
    [flush],
  )

  useEffect(() => () => clearTimeout(timer.current), [])

  return {
    shown: occupancy + pending,
    busy: pending !== 0,
    failed,
    step,
  }
}
