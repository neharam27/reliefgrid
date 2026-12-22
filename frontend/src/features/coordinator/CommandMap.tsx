import type { Map as MapLibre, MapGeoJSONFeature } from 'maplibre-gl'
import { Home, Footprints, Ship, Truck, Waves, Cross, User } from 'lucide-react'
import { useReducedMotion } from 'framer-motion'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Layer, Source, type MapLayerMouseEvent, type MapRef } from 'react-map-gl/maplibre'
import { MapMarker as Marker } from '@/components/map/MapMarker'
import type { Theme } from '@/app/theme'
import { MapView } from '@/components/map/MapView'
import { ErrorState } from '@/components/feedback'
import i18n from '@/lib/i18n'
import type { Camp, HelpRequest, Volunteer } from '@/lib/api/types'
import { URGENCY, type Urgency } from '@/lib/domain'
import { isActive } from './board'
import { duplicateLinks } from './cluster'
import { ICON_RATIO, drawUrgencyIcon, imageName } from './map-icons'
import { useDashboard } from './state'

const COLOR = {
  critical: URGENCY.critical.color,
  high: URGENCY.high.color,
  medium: URGENCY.medium.color,
  low: URGENCY.low.color,
}
const URGENCIES = Object.keys(URGENCY) as Urgency[]
const HELD = new Set(['claimed', 'en_route', 'on_site'])
const MAX_PULSES = 60

const located = (r: HelpRequest): r is HelpRequest & { lat: number; lng: number } =>
  r.lat != null && r.lng != null

/** Current positions for the end-to-end tests to look at; nothing else uses this. */
declare global {
  interface Window {
    __reliefgrid?: { map: MapLibre }
  }
}

function requestFeatures(board: HelpRequest[]) {
  return {
    type: 'FeatureCollection' as const,
    features: board
      .filter((r) => isActive(r) && located(r))
      .map((r) => ({
        type: 'Feature' as const,
        geometry: { type: 'Point' as const, coordinates: [r.lng ?? 0, r.lat ?? 0] },
        properties: {
          id: r.id,
          urgency: r.urgency,
          rank: URGENCY[r.urgency].rank,
          status: r.status,
          held: HELD.has(r.status),
          duplicate: !r.is_primary,
        },
      })),
  }
}

/** Open need only, weighted by urgency, for the heat map. */
function needFeatures(board: HelpRequest[]) {
  return {
    type: 'FeatureCollection' as const,
    features: board
      .filter((r) => (r.status === 'open' || r.status === 'needs_review') && located(r))
      .map((r) => ({
        type: 'Feature' as const,
        geometry: { type: 'Point' as const, coordinates: [r.lng ?? 0, r.lat ?? 0] },
        properties: { weight: 0.3 + 0.7 * (URGENCY[r.urgency].rank / 3) },
      })),
  }
}

const byRank = (property: unknown) => [
  'match',
  property,
  3,
  COLOR.critical,
  2,
  COLOR.high,
  1,
  COLOR.medium,
  COLOR.low,
]

const VEHICLE_ICON = {
  boat: Ship,
  vehicle: Truck,
  foot: Footprints,
  swimmer: Waves,
  medical: Cross,
}

export function CampRing({ camp, onClick }: { camp: Camp; onClick: () => void }) {
  const share = camp.capacity ? Math.min(1, camp.occupancy / camp.capacity) : 0
  const color =
    share >= 0.9 ? 'var(--u-critical)' : share >= 0.7 ? 'var(--u-medium)' : 'var(--accent)'
  const radius = 15
  const circumference = 2 * Math.PI * radius
  return (
    <button
      onClick={onClick}
      title={`${camp.name}: ${camp.occupancy} of ${camp.capacity} places taken`}
      aria-label={`${camp.name}, ${camp.occupancy} of ${camp.capacity} places taken`}
      className="grid size-9 place-items-center rounded-full bg-elev"
    >
      <svg viewBox="0 0 36 36" className="col-start-1 row-start-1 size-9 -rotate-90" aria-hidden>
        <circle cx="18" cy="18" r={radius} fill="none" stroke="var(--border)" strokeWidth="3" />
        <circle
          cx="18"
          cy="18"
          r={radius}
          fill="none"
          stroke={color}
          strokeWidth="3"
          strokeLinecap="round"
          strokeDasharray={`${share * circumference} ${circumference}`}
        />
      </svg>
      <Home aria-hidden className="col-start-1 row-start-1 size-3.5 text-ink" />
    </button>
  )
}

const GLIDE_MS = 3000

/** A position that slides to where it is next reported, rather than jumping there. */
function useGlide(lat: number, lng: number): [number, number] {
  const still = useReducedMotion()
  const [at, setAt] = useState<[number, number]>([lat, lng])
  const shown = useRef(at)
  useEffect(() => {
    const [fromLat, fromLng] = shown.current
    const began = performance.now()
    let frame = requestAnimationFrame(function step(now) {
      const t = still ? 1 : Math.min(1, (now - began) / GLIDE_MS)
      shown.current = [fromLat + (lat - fromLat) * t, fromLng + (lng - fromLng) * t]
      setAt(shown.current)
      if (t < 1) frame = requestAnimationFrame(step)
    })
    return () => cancelAnimationFrame(frame)
  }, [lat, lng, still])
  return at
}

function VolunteerMarker({ volunteer }: { volunteer: Volunteer }) {
  const [lat, lng] = useGlide(volunteer.lat, volunteer.lng)
  return (
    <Marker latitude={lat} longitude={lng}>
      <VolunteerDot volunteer={volunteer} />
    </Marker>
  )
}

function VolunteerDot({ volunteer }: { volunteer: Volunteer }) {
  const kind = volunteer.capabilities.find((c) => c in VEHICLE_ICON) as
    keyof typeof VEHICLE_ICON | undefined
  const Icon = kind ? VEHICLE_ICON[kind] : User
  const load = volunteer.active_tasks
    ? i18n.t('coord.volunteerTasks', { count: volunteer.active_tasks })
    : i18n.t('coord.volunteerFree')
  return (
    <div
      title={`${volunteer.name} · ${load}`}
      className={`grid size-6 place-items-center rounded-md border border-accent ${
        volunteer.active_tasks ? 'bg-accent text-accent-ink' : 'bg-elev text-accent'
      }`}
    >
      <Icon aria-hidden className="size-3.5" />
    </div>
  )
}

interface Props {
  theme: Theme
  requests: HelpRequest[]
  camps: Camp[]
  volunteers: Volunteer[]
  onSelectCamp: (camp: Camp) => void
}

export function CommandMap({ theme, requests, camps, volunteers, onSelectCamp }: Props) {
  const map = useRef<MapRef>(null)
  const { layers, selectedId, hoveredId, select } = useDashboard()
  const crash = useDashboard((s) => s.mapError)
  const setMapError = useDashboard((s) => s.setMapError)

  const points = useMemo(() => requestFeatures(requests), [requests])
  const need = useMemo(() => needFeatures(requests), [requests])
  const links = useMemo(() => duplicateLinks(requests), [requests])
  const pulses = useMemo(
    () =>
      requests
        .filter(
          (r) => r.urgency === 'critical' && (r.status === 'open' || r.status === 'needs_review'),
        )
        .filter(located)
        .slice(0, MAX_PULSES),
    [requests],
  )

  // The map is created asynchronously, so the marker images are supplied once it has loaded,
  // and again whenever a theme change swaps the style (which discards them).
  const onLoad = () => {
    const instance = map.current?.getMap()
    if (!instance) return
    const supply = (name: string) => {
      const urgency = URGENCIES.find((u) => imageName(u) === name)
      if (urgency && !instance.hasImage(name)) {
        instance.addImage(name, drawUrgencyIcon(urgency), { pixelRatio: ICON_RATIO })
      }
    }
    URGENCIES.forEach((u) => supply(imageName(u)))
    instance.on('styleimagemissing', (event) => supply(event.id))
    if (import.meta.env.DEV || import.meta.env.VITE_E2E) window.__reliefgrid = { map: instance }
  }

  useEffect(() => {
    const target = requests.find((r) => r.id === selectedId)
    if (!target || !located(target)) return
    const instance = map.current?.getMap()
    instance?.easeTo({
      center: [target.lng, target.lat],
      zoom: Math.max(instance.getZoom(), 13.5),
      duration: 600,
    })
  }, [selectedId, requests])

  const onClick = (event: MapLayerMouseEvent) => {
    const feature: MapGeoJSONFeature | undefined = event.features?.[0]
    if (!feature) return select(null)
    const instance = map.current?.getMap()
    if (feature.properties['cluster'] && instance) {
      const source = instance.getSource('requests') as unknown as {
        getClusterExpansionZoom: (id: number) => Promise<number>
      }
      void source.getClusterExpansionZoom(feature.properties['cluster_id']).then((zoom) => {
        if (feature.geometry.type === 'Point') {
          instance.easeTo({ center: feature.geometry.coordinates as [number, number], zoom })
        }
      })
    } else {
      select(String(feature.properties['id']))
    }
  }

  if (crash) {
    return (
      <ErrorState message={`The map could not start: ${crash}`} onRetry={() => setMapError(null)} />
    )
  }

  return (
    <MapView
      ref={map}
      theme={theme}
      onLoad={onLoad}
      onClick={onClick}
      onError={(e) => {
        // Missing tiles or fonts are routine offline; only a dead renderer is a crash.
        if (/webgl/i.test(String(e.error?.message))) setMapError(e.error.message)
      }}
      interactiveLayerIds={['clusters', 'points']}
      cursor="auto"
    >
      {layers.heatmap && (
        <Source id="need" type="geojson" data={need}>
          <Layer
            id="heat"
            type="heatmap"
            maxzoom={15}
            paint={{
              'heatmap-weight': ['get', 'weight'],
              'heatmap-radius': ['interpolate', ['linear'], ['zoom'], 9, 18, 14, 42],
              'heatmap-intensity': ['interpolate', ['linear'], ['zoom'], 9, 0.6, 14, 1.4],
              'heatmap-color': [
                'interpolate',
                ['linear'],
                ['heatmap-density'],
                0,
                'rgba(249,115,22,0)',
                0.3,
                'rgba(249,115,22,0.35)',
                0.6,
                'rgba(239,68,68,0.6)',
                1,
                'rgba(239,68,68,0.9)',
              ],
              // Fades out as the individual markers become readable.
              'heatmap-opacity': ['interpolate', ['linear'], ['zoom'], 10, 0.85, 14, 0],
            }}
          />
        </Source>
      )}

      {layers.duplicates && (
        <>
          <Source id="duplicate-links" type="geojson" data={links.lines}>
            <Layer
              id="duplicate-lines"
              type="line"
              paint={{ 'line-color': '#38bdf8', 'line-width': 2, 'line-dasharray': [2, 2] }}
            />
          </Source>
          <Source id="duplicate-heads" type="geojson" data={links.heads}>
            <Layer
              id="duplicate-halo"
              type="circle"
              paint={{
                'circle-radius': 22,
                'circle-color': 'rgba(56,189,248,0.12)',
                'circle-stroke-width': 2,
                'circle-stroke-color': '#38bdf8',
              }}
            />
            <Layer
              id="duplicate-count"
              type="symbol"
              layout={{
                'text-field': ['concat', '×', ['to-string', ['get', 'count']]],
                'text-font': ['Open Sans Bold'],
                'text-size': 12,
                'text-offset': [1.6, -1.6],
                'text-allow-overlap': true,
              }}
              paint={{
                'text-color': '#38bdf8',
                'text-halo-color': '#0b1220',
                'text-halo-width': 1.5,
              }}
            />
          </Source>
        </>
      )}

      {layers.requests && (
        <Source
          id="requests"
          type="geojson"
          data={points}
          cluster
          clusterRadius={44}
          clusterMaxZoom={13}
          clusterProperties={{ rank: ['max', ['get', 'rank']] }}
        >
          <Layer
            id="clusters"
            type="circle"
            filter={['has', 'point_count']}
            paint={{
              'circle-color': byRank(['get', 'rank']) as never,
              'circle-radius': ['step', ['get', 'point_count'], 16, 10, 20, 50, 26],
              'circle-opacity': 0.85,
              'circle-stroke-width': 2,
              'circle-stroke-color': '#ffffff',
            }}
          />
          <Layer
            id="cluster-count"
            type="symbol"
            filter={['has', 'point_count']}
            layout={{
              'text-field': ['get', 'point_count_abbreviated'],
              'text-font': ['Open Sans Bold'],
              'text-size': 12,
            }}
            paint={{ 'text-color': '#0b1220' }}
          />
          <Layer
            id="selected"
            type="circle"
            filter={['==', ['get', 'id'], selectedId ?? hoveredId ?? '']}
            paint={{
              'circle-radius': 22,
              'circle-color': 'rgba(0,0,0,0)',
              'circle-stroke-width': 3,
              'circle-stroke-color': '#38bdf8',
            }}
          />
          <Layer
            id="points"
            type="symbol"
            filter={['!', ['has', 'point_count']]}
            layout={{
              'icon-image': ['concat', 'urgency-', ['get', 'urgency']],
              'icon-allow-overlap': true,
              'icon-size': 1,
            }}
            paint={{
              'icon-opacity': ['case', ['get', 'held'], 0.55, ['get', 'duplicate'], 0.75, 1],
            }}
          />
        </Source>
      )}

      {layers.requests &&
        pulses.map((r) => (
          <Marker key={r.id} latitude={r.lat} longitude={r.lng} style={{ pointerEvents: 'none' }}>
            <div className="pulse-ring" />
          </Marker>
        ))}

      {layers.camps &&
        camps.map((camp) => (
          <Marker key={camp.id} latitude={camp.lat} longitude={camp.lng}>
            <CampRing camp={camp} onClick={() => onSelectCamp(camp)} />
          </Marker>
        ))}

      {layers.volunteers && volunteers.map((v) => <VolunteerMarker key={v.id} volunteer={v} />)}
    </MapView>
  )
}
