/** Where volunteers and camp managers land until their screens exist. */
import { useTheme } from '@/app/theme'
import { EmptyState } from '@/components/feedback'
import { Button } from '@/components/ui/button'
import { signOut } from '@/features/auth/session'
import { useAuth } from '@/features/auth/store'

export function NotBuilt({ screen }: { screen: string }) {
  useTheme('field')
  const user = useAuth((s) => s.user)
  return (
    <main className="mx-auto max-w-sm pt-16">
      <EmptyState title={`The ${screen} screen is not built yet`}>
        Signed in as {user?.name}. Your account works; this screen comes in a later release.
      </EmptyState>
      <div className="flex justify-center">
        <Button variant="outline" onClick={() => void signOut()}>
          Sign out
        </Button>
      </div>
    </main>
  )
}
