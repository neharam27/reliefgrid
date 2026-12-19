import { Check, GitMerge, Undo2 } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Layer, Source } from 'react-map-gl/maplibre'
import { MapMarker as Marker } from '@/components/map/MapMarker'
import { useTheme } from '@/app/theme'
import { TimeAgo } from '@/components/feedback'
import { MapView } from '@/components/map/MapView'
import { StatusPill } from '@/components/urgency'
import { Button } from '@/components/ui/button'
import type { ClusterMember, RequestDetail } from '@/lib/api/types'
import { cn } from '@/lib/cn'
import { VULNERABLE } from '@/lib/domain'
import {
  DUPLICATE_RADIUS_M,
  canMerge,
  circlePolygon,
  similarityPercent,
  timeDelta,
} from './cluster'
import { useDecision } from './queries'
import { notify } from './toast'

const located = (m: ClusterMember): m is ClusterMember & { lat: number; lng: number } =>
  m.lat != null && m.lng != null

function Dot({ member, picked }: { member: ClusterMember; picked: boolean }) {
  const { t } = useTranslation()
  const merged = member.status === 'merged'
  return (
    <span
      className={cn(
        'block rounded-full border-2 border-white',
        member.is_primary ? 'size-4 bg-accent' : 'size-3 bg-high',
        merged && 'bg-dim opacity-70',
        picked && 'ring-2 ring-accent ring-offset-1',
      )}
      title={member.summary_en ?? member.area ?? t('cluster.report')}
    />
  )
}

/** Duplicate reports about one incident: where they are, how alike, and what to do with them. */
export function ClusterPanel({ request }: { request: RequestDetail }) {
  const { t } = useTranslation()
  const theme = useTheme('coord')
  const decide = useDecision()
  const [picked, setPicked] = useState<Set<string>>(new Set())
  const members = useMemo(() => request.cluster ?? [], [request.cluster])
  const clusterId = request.cluster_id
  const primary = members.find((m) => m.is_primary)
  const mergeable = members.filter(canMerge)
  const centre = primary && located(primary) ? primary : members.find(located)

  if (!clusterId || members.length < 2 || !primary) return null

  const toggle = (id: string) =>
    setPicked((current) => {
      const next = new Set(current)
      if (!next.delete(id)) next.add(id)
      return next
    })

  const mergeAll = async (ids: string[]) => {
    try {
      for (const id of ids) {
        await decide.mutateAsync({ kind: 'merge', id, clusterId })
      }
      setPicked(new Set())
      notify(t('cluster.merged', { count: ids.length }))
    } catch (error) {
      notify(error instanceof Error ? error.message : t('cluster.mergeFailed'), 'error')
    }
  }
  const separate = (member: ClusterMember) =>
    decide.mutate(
      { kind: 'split', id: member.id },
      {
        onSuccess: () => {
          setPicked((current) => {
            const next = new Set(current)
            next.delete(member.id)
            return next
          })
          notify(t('cluster.separated'))
        },
        onError: (error) => notify(error.message, 'error'),
      },
    )

  return (
    <section aria-label={t('cluster.title')} data-testid="cluster-panel" className="space-y-2">
      <h3 className="text-xs font-medium text-dim">
        {t('cluster.heading', { count: members.length })}
      </h3>

      {centre && (
        <div
          className="h-48 overflow-hidden rounded-panel border border-line"
          aria-label={t('cluster.map', { metres: DUPLICATE_RADIUS_M })}
        >
          <MapView
            theme={theme}
            initialViewState={{ latitude: centre.lat, longitude: centre.lng, zoom: 13.8 }}
            scrollZoom={false}
          >
            <Source
              id="reach"
              type="geojson"
              data={{
                type: 'Feature',
                properties: {},
                geometry: circlePolygon(centre.lat, centre.lng, DUPLICATE_RADIUS_M),
              }}
            >
              <Layer
                id="reach-fill"
                type="fill"
                paint={{ 'fill-color': '#38bdf8', 'fill-opacity': 0.1 }}
              />
              <Layer
                id="reach-line"
                type="line"
                paint={{ 'line-color': '#38bdf8', 'line-width': 1.5, 'line-dasharray': [3, 2] }}
              />
            </Source>
            {members.filter(located).map((m) => (
              <Marker key={m.id} latitude={m.lat} longitude={m.lng}>
                <Dot member={m} picked={picked.has(m.id)} />
              </Marker>
            ))}
          </MapView>
        </div>
      )}

      <ul className="space-y-1.5">
        {members.map((m) => (
          <li
            key={m.id}
            data-testid="cluster-member"
            className="rounded-control border border-line p-2 text-xs"
          >
            <div className="flex items-start gap-2">
              {canMerge(m) ? (
                <input
                  type="checkbox"
                  className="mt-0.5 size-4 accent-[var(--accent)]"
                  checked={picked.has(m.id)}
                  onChange={() => toggle(m.id)}
                  aria-label={t('cluster.select', { place: m.area ?? t('cluster.unknownArea') })}
                />
              ) : (
                <span className="mt-0.5 size-4 shrink-0" aria-hidden />
              )}
              <div className="min-w-0 flex-1">
                <p className="font-medium">
                  {m.is_primary ? t('cluster.primary') : t('cluster.duplicate')}
                  {m.id === request.id && (
                    <span className="text-dim"> · {t('cluster.thisOne')}</span>
                  )}
                </p>
                <p className="line-clamp-2 text-dim">
                  {m.summary_en ?? m.area ?? t('cluster.noSummary')}
                </p>
                <p className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-dim">
                  <StatusPill status={m.status} />
                  {!m.is_primary && (
                    <>
                      <span className="num" title={t('cluster.alikeHint')}>
                        {t('cluster.alike', { percent: similarityPercent(m.similarity) })}
                      </span>
                      <span className="num">{timeDelta(primary.created_at, m.created_at)}</span>
                    </>
                  )}
                  {m.people_count != null && (
                    <span>{t('ticker.people', { count: m.people_count })}</span>
                  )}
                  {(m.vulnerable ?? []).map((v) => (
                    <span key={v}>{VULNERABLE[v] ?? v}</span>
                  ))}
                  <TimeAgo value={m.created_at} />
                </p>
              </div>
              {canMerge(m) && (
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => separate(m)}
                  disabled={decide.isPending}
                  aria-label={t('cluster.notDuplicateOf', {
                    place: m.area ?? t('cluster.unknownArea'),
                  })}
                >
                  <Undo2 aria-hidden className="size-3.5" />
                  {t('cluster.notDuplicate')}
                </Button>
              )}
            </div>
          </li>
        ))}
      </ul>

      {mergeable.length > 0 ? (
        <div className="flex flex-wrap gap-2">
          <Button
            size="sm"
            disabled={picked.size === 0 || decide.isPending}
            onClick={() => void mergeAll([...picked])}
          >
            <GitMerge aria-hidden className="size-3.5" />
            {t('cluster.mergeSelected', { count: picked.size })}
          </Button>
          <Button
            size="sm"
            variant="outline"
            disabled={decide.isPending}
            onClick={() => void mergeAll(mergeable.map((m) => m.id))}
          >
            <Check aria-hidden className="size-3.5" />
            {t('cluster.mergeAll', { count: mergeable.length })}
          </Button>
        </div>
      ) : (
        <p className="text-xs text-dim">{t('cluster.nothingLeft')}</p>
      )}
      <p className="text-xs text-dim">{t('cluster.mergeNote')}</p>
    </section>
  )
}
