import { useAuth } from '@/features/auth/store'
import type { User } from '@/lib/api/types'

/** The signed-in volunteer. Only for screens behind the role guard. */
export function useVolunteer(): User {
  const user = useAuth((s) => s.user)
  if (!user) throw new Error('No volunteer is signed in')
  return user
}
