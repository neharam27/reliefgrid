import { Download } from 'lucide-react'
import { useState } from 'react'
import { Button } from '@/components/ui/button'
import { MAP_STYLES } from '@/components/map/MapView'
import type { Point } from '@/lib/geo'
import { addressesFor, download } from './tiles'

async function json(url: string): Promise<unknown> {
  const response = await fetch(url)
  if (!response.ok) throw new Error(`${response.status}`)
  return response.json()
}

type State =
  | { step: 'idle' }
  | { step: 'working'; done: number; total: number }
  | { step: 'finished'; message: string }

export function DownloadArea({ here }: { here: Point | null }) {
  const [state, setState] = useState<State>({ step: 'idle' })

  const start = async () => {
    if (!here) return
    if (!navigator.serviceWorker?.controller) {
      setState({
        step: 'finished',
        message: 'Offline maps need the built app. Reload it once and try again.',
      })
      return
    }
    setState({ step: 'working', done: 0, total: 0 })
    try {
      const urls = await addressesFor(MAP_STYLES.field, here, json)
      let failed = 0
      await download(urls, (done, lost) => {
        failed = lost
        setState({ step: 'working', done, total: urls.length })
      })
      setState({
        step: 'finished',
        message:
          urls.length === 0
            ? 'This map has nothing to download.'
            : failed
              ? `Saved ${urls.length - failed} of ${urls.length} map files. Try again for the rest.`
              : 'The map within 5 km is saved for 7 days.',
      })
    } catch {
      setState({ step: 'finished', message: 'Could not download the map. Check your connection.' })
    }
  }

  return (
    <div className="space-y-2">
      <Button
        variant="outline"
        size="lg"
        className="w-full"
        disabled={!here || state.step === 'working'}
        onClick={() => void start()}
      >
        <Download aria-hidden className="size-5" />
        Download my area for offline
      </Button>
      {state.step === 'working' && (
        <div>
          <progress
            className="h-2 w-full"
            aria-label="Downloading the map"
            value={state.done}
            max={state.total || 1}
          />
          <p className="num text-xs text-dim">
            {state.done} of {state.total || '…'}
          </p>
        </div>
      )}
      {state.step === 'finished' && (
        <p role="status" className="text-sm text-dim">
          {state.message}
        </p>
      )}
    </div>
  )
}
