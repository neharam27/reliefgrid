import { useAuth } from './store'

let pending: Promise<string | null> | null = null

async function swapCookie(): Promise<string | null> {
  let response: Response
  try {
    response = await fetch('/api/v1/auth/refresh', { method: 'POST', credentials: 'same-origin' })
  } catch {
    return null // offline: stay signed in and try again later
  }
  if (!response.ok) {
    if (response.status === 401) useAuth.getState().clear()
    return null
  }
  const session = await response.json()
  useAuth.getState().start(session)
  return session.access_token
}

async function locked(): Promise<string | null> {
  return navigator.locks ? await navigator.locks.request('rg-refresh', swapCookie) : swapCookie()
}

/** A new access token, or null.
 *
 *  The server treats a refresh token used twice as stolen and ends the whole login, so
 *  only one refresh may run at a time: in this tab, and across tabs with a lock. */
export function refreshSession(): Promise<string | null> {
  if (!pending) {
    pending = locked().finally(() => {
      pending = null
    })
  }
  return pending
}

export async function signOut(): Promise<void> {
  try {
    await fetch('/api/v1/auth/logout', { method: 'POST', credentials: 'same-origin' })
  } catch {
    // Offline: this device forgets the session; the server's copy expires by itself.
  } finally {
    useAuth.getState().clear()
    await window.caches?.delete('rg-api') // nothing this person read stays behind
  }
}
