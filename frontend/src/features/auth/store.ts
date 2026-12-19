/** Who is signed in. The access token lives only in memory; the refresh token is in an
 *  httpOnly cookie that page scripts cannot read (ADR-004). */
import { create } from 'zustand'
import type { Role, User } from '@/lib/api/types'

interface Session {
  access_token: string
  user: User
}

interface AuthState {
  status: 'loading' | 'signedIn' | 'signedOut'
  accessToken: string | null
  user: User | null
  start: (session: Session) => void
  clear: () => void
}

/** Only a hint that a cookie is probably there, to skip a pointless request when it is not. */
const HINT = 'rg.session'
/** A volunteer's name and role, never a token, so their app opens without a connection. */
const PROFILE = 'rg.user'

function cachedVolunteer(): User | null {
  try {
    const user = JSON.parse(localStorage.getItem(PROFILE) ?? 'null') as User | null
    return localStorage.getItem(HINT) && user?.role === 'volunteer' ? user : null
  } catch {
    return null
  }
}

export const useAuth = create<AuthState>()((set) => {
  const cached = cachedVolunteer()
  return {
    status: cached ? 'signedIn' : localStorage.getItem(HINT) ? 'loading' : 'signedOut',
    accessToken: null,
    user: cached,
    start: ({ access_token, user }) => {
      localStorage.setItem(HINT, '1')
      if (user.role === 'volunteer') localStorage.setItem(PROFILE, JSON.stringify(user))
      else localStorage.removeItem(PROFILE)
      set({ status: 'signedIn', accessToken: access_token, user })
    },
    clear: () => {
      localStorage.removeItem(HINT)
      localStorage.removeItem(PROFILE)
      set({ status: 'signedOut', accessToken: null, user: null })
    },
  }
})

export const HOME_FOR: Record<Role, string> = {
  coordinator: '/coord',
  admin: '/admin',
  volunteer: '/volunteer',
  camp_manager: '/camp',
}
