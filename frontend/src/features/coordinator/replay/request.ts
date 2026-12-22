/** The landing page asking for a replay, carried through sign-in to the dashboard. */

const KEY = 'rg.replay'
const FRESH_MS = 60_000

// Session storage rather than the address, so that a link from elsewhere cannot start one.
export const requestReplay = () => sessionStorage.setItem(KEY, String(Date.now()))

/** True once, if a replay was asked for just now. */
export function takeReplayRequest(): boolean {
  const asked = Number(sessionStorage.getItem(KEY))
  sessionStorage.removeItem(KEY)
  return Date.now() - asked < FRESH_MS
}
