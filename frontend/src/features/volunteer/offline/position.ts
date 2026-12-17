import { useEffect, useState } from 'react'
import { api, unwrap } from '@/lib/api/client'
import { distanceMetres, pointOf, type Point } from '@/lib/geo'
import { readMeta, writeMeta } from '@/lib/db'
import { syncNow } from './sync'
import { useLive } from './useLive'

const REPORT_EVERY_MS = 15_000

/**
 * Where the volunteer is: the phone's own fix if it allows one, otherwise the last position
 * the server had. A new fix is reported so that nearby tasks follow the volunteer.
 */
export function usePosition(): Point | null {
  const [fix, setFix] = useState<Point | null>(null)
  const me = useLive(() => readMeta('me'), [])

  useEffect(() => {
    if (!('geolocation' in navigator)) return
    let reported = 0
    let last: Point | null = null
    const watch = navigator.geolocation.watchPosition(
      ({ coords }) => {
        const here = { lat: coords.latitude, lng: coords.longitude }
        setFix(here)
        if (!navigator.onLine || Date.now() - reported < REPORT_EVERY_MS) return
        reported = Date.now()
        const moved = !last || distanceMetres(last, here) > 250
        last = here
        void unwrap(api.POST('/api/v1/volunteers/me/location', { body: here }))
          .then(async (saved) => {
            await writeMeta('me', saved)
            if (moved) await syncNow()
          })
          .catch(() => {})
      },
      () => {}, // refused or unavailable: the last known position is used
      { enableHighAccuracy: true, maximumAge: 10_000 },
    )
    return () => navigator.geolocation.clearWatch(watch)
  }, [])

  return fix ?? (me ? pointOf(me) : null)
}
