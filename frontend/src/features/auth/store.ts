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

export const useAuth = create<AuthState>()((set) => ({
  status: localStorage.getItem(HINT) ? 'loading' : 'signedOut',
  accessToken: null,
  user: null,
  start: ({ access_token, user }) => {
    localStorage.setItem(HINT, '1')
    set({ status: 'signedIn', accessToken: access_token, user })
  },
  clear: () => {
    localStorage.removeItem(HINT)
    set({ status: 'signedOut', accessToken: null, user: null })
  },
}))

export const HOME_FOR: Record<Role, string> = {
  coordinator: '/coord',
  admin: '/coord',
  volunteer: '/volunteer',
  camp_manager: '/camp',
}
