import { Download } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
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
  const { t } = useTranslation()
  const [state, setState] = useState<State>({ step: 'idle' })

  const start = async () => {
    if (!here) return
    if (!navigator.serviceWorker?.controller) {
      setState({
        step: 'finished',
        message: t('download.needsBuiltApp'),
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
            ? t('download.nothing')
            : failed
              ? t('download.partial', { saved: urls.length - failed, total: urls.length })
              : t('download.saved'),
      })
    } catch {
      setState({ step: 'finished', message: t('download.failed') })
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
        {t('download.button')}
      </Button>
      {state.step === 'working' && (
        <div>
          <progress
            className="h-2 w-full"
            aria-label={t('download.working')}
            value={state.done}
            max={state.total || 1}
          />
          <p className="num text-xs text-dim">
            {t('download.progress', { done: state.done, total: state.total || '…' })}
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
