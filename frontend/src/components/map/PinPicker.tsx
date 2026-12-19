import { LocateFixed } from 'lucide-react'
import { useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { type MapRef } from 'react-map-gl/maplibre'
import { MapMarker as Marker } from './MapMarker'
import { Button } from '@/components/ui/button'
import { CHENNAI, MapView } from './MapView'

export interface Pin {
  lat: number
  lng: number
}

/** A map with one draggable pin. Click anywhere to move it. */
export function PinPicker({
  value,
  onChange,
  height = 260,
}: {
  value: Pin | null
  onChange: (pin: Pin) => void
  height?: number
}) {
  const { t } = useTranslation()
  const map = useRef<MapRef>(null)
  const [note, setNote] = useState<string | null>(null)

  const locate = () => {
    if (!navigator.geolocation) return setNote(t('pin.unsupported'))
    setNote(t('pin.finding'))
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => {
        setNote(null)
        onChange({ lat: coords.latitude, lng: coords.longitude })
        map.current?.flyTo({ center: [coords.longitude, coords.latitude], zoom: 15 })
      },
      () => setNote(t('pin.failed')),
      { enableHighAccuracy: true, timeout: 10_000 },
    )
  }

  return (
    <div className="space-y-2">
      <div className="overflow-hidden rounded-panel border border-line" style={{ height }}>
        <MapView
          ref={map}
          theme="field"
          initialViewState={
            value ? { latitude: value.lat, longitude: value.lng, zoom: 15 } : CHENNAI
          }
          onClick={(e) => onChange({ lat: e.lngLat.lat, lng: e.lngLat.lng })}
        >
          {value && (
            <Marker
              latitude={value.lat}
              longitude={value.lng}
              draggable
              onDragEnd={(e) => onChange({ lat: e.lngLat.lat, lng: e.lngLat.lng })}
            />
          )}
        </MapView>
      </div>
      <Button variant="outline" size="sm" onClick={locate}>
        <LocateFixed aria-hidden className="size-4" />
        {t('pin.useMine')}
      </Button>
      {note && (
        <p role="status" className="text-sm text-dim">
          {note}
        </p>
      )}
    </div>
  )
}
