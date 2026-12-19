import { useTranslation } from 'react-i18next'
import { URGENCY } from '@/lib/domain'
import { LAYERS, useDashboard } from './state'

export function LayerControl() {
  const { t } = useTranslation()
  const { layers, toggleLayer } = useDashboard()
  return (
    <section aria-label={t('layers.title')} className="glass w-52 p-3 text-sm">
      <h2 className="mb-1.5 text-xs font-medium text-dim">{t('layers.title')}</h2>
      {LAYERS.map((layer) => (
        <label key={layer} className="flex min-h-7 cursor-pointer items-center gap-2">
          <input
            type="checkbox"
            checked={layers[layer]}
            onChange={() => toggleLayer(layer)}
            className="size-4 accent-[var(--accent)]"
          />
          {t(`layers.${layer}`)}
        </label>
      ))}
      <ul className="mt-2 grid grid-cols-2 gap-x-2 gap-y-1 border-t border-line pt-2 text-xs text-dim">
        {Object.values(URGENCY).map(({ label, icon: Icon, color }) => (
          <li key={label} className="flex items-center gap-1.5">
            <Icon aria-hidden className="size-3.5" style={{ color }} />
            {label}
          </li>
        ))}
      </ul>
    </section>
  )
}
