import 'maplibre-gl/dist/maplibre-gl.css'
import { forwardRef } from 'react'
import { Map, type MapProps, type MapRef } from 'react-map-gl/maplibre'
import type { Theme } from '@/app/theme'

export const MAP_STYLES: Record<Theme, string> = {
  command:
    import.meta.env.VITE_MAP_STYLE_DARK ??
    'https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json',
  field:
    import.meta.env.VITE_MAP_STYLE_LIGHT ??
    'https://basemaps.cartocdn.com/gl/positron-gl-style/style.json',
}

export const CHENNAI = { latitude: 13.05, longitude: 80.22, zoom: 11 }

/** The basemap follows the theme: Dark Matter in the control room, Positron elsewhere. */
export const MapView = forwardRef<MapRef, MapProps & { theme: Theme }>(function MapView(
  { theme, ...props },
  ref,
) {
  return (
    <Map
      ref={ref}
      mapStyle={MAP_STYLES[theme]}
      initialViewState={CHENNAI}
      style={{ width: '100%', height: '100%' }}
      attributionControl={{ compact: true }}
      {...props}
    />
  )
})
