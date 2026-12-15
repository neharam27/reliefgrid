/** A plain front door. The full landing page is Phase 6. */
import { Link } from 'react-router'
import { useTheme } from '@/app/theme'
import { Button } from '@/components/ui/button'

export function Component() {
  useTheme('field')
  return (
    <main className="mx-auto max-w-md px-4 py-16 text-center">
      <h1 className="text-3xl font-semibold">ReliefGrid</h1>
      <p className="mt-3 text-dim">
        Flood-response coordination for Chennai: every call for help in one place, so nobody is
        missed and nobody is sent twice.
      </p>
      <div className="mt-8 flex flex-col gap-3">
        <Button asChild size="lg">
          <Link to="/report">I need help</Link>
        </Button>
        <Button asChild size="lg" variant="outline">
          <Link to="/login">Coordinator and volunteer sign-in</Link>
        </Button>
      </div>
    </main>
  )
}
