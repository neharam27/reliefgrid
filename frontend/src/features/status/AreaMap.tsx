import type { CircleLayerSpecification } from 'maplibre-gl'
import { useMemo, useState } from 'react'
import { Layer, Source } from 'react-map-gl/maplibre'
import type { Theme } from '@/app/theme'
import { CHENNAI, MapView } from '@/components/map/MapView'
import type { PublicStatus } from '@/lib/api/types'

/** Circles at neighbourhood centres. Their size is the number of requests still open there. */
const circles = (theme: Theme): Omit<CircleLayerSpecification, 'source'> => ({
  id: 'areas',
  type: 'circle',
  paint: {
    'circle-radius': ['interpolate', ['linear'], ['get', 'total'], 1, 9, 10, 20, 40, 38],
    'circle-color': theme === 'command' ? '#38bdf8' : '#0369a1',
    'circle-opacity': 0.55,
    'circle-stroke-width': 2,
    'circle-stroke-color': theme === 'command' ? '#e0f2fe' : '#ffffff',
  },
})

/** Draws what the public status page counts, and nothing finer than a neighbourhood. */
export function AreaMap({
  areas,
  theme,
  interactive = true,
}: {
  areas: PublicStatus['areas']
  theme: Theme
  interactive?: boolean
}) {
  const data = useMemo(
    () => ({
      type: 'FeatureCollection' as const,
      features: areas.flatMap((area) =>
        area.centre_lat == null || area.centre_lng == null
          ? []
          : [
              {
                type: 'Feature' as const,
                properties: { total: area.waiting + area.being_helped },
                geometry: {
                  type: 'Point' as const,
                  coordinates: [area.centre_lng, area.centre_lat],
                },
              },
            ],
      ),
    }),
    [areas],
  )
  // Frame every area from the start, so that none lies outside a narrow screen. After that the
  // map stays where the visitor leaves it.
  const [view] = useState(() => {
    const points = areas.flatMap((a) =>
      a.centre_lat == null || a.centre_lng == null ? [] : [[a.centre_lng, a.centre_lat] as const],
    )
    if (points.length === 0) return CHENNAI
    const lngs = points.map(([lng]) => lng)
    const lats = points.map(([, lat]) => lat)
    return {
      bounds: [
        [Math.min(...lngs), Math.min(...lats)],
        [Math.max(...lngs), Math.max(...lats)],
      ] as [[number, number], [number, number]],
      fitBoundsOptions: { padding: 48, maxZoom: 12 },
    }
  })

  return (
    <MapView
      initialViewState={view}
      theme={theme}
      interactive={interactive}
      attributionControl={interactive ? { compact: true } : false}
    >
      <Source id="areas" type="geojson" data={data}>
        <Layer {...circles(theme)} />
      </Source>
    </MapView>
  )
}
