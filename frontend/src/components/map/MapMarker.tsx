import { useEffect, useRef, type ComponentProps } from 'react'
import { Marker, type MarkerInstance } from 'react-map-gl/maplibre'

/**
 * A map marker whose own wrapper is not a control. MapLibre makes the wrapper a focusable
 * "Map marker" button, which breaks the real button inside it (a control may not sit inside
 * another), so the wrapper is made plain and the content carries the role and the name.
 */
export function MapMarker(props: ComponentProps<typeof Marker>) {
  const marker = useRef<MarkerInstance>(null)
  // After every render: MapLibre sets these when the marker joins the map, which happens after
  // this component's ref is set, and again when it moves.
  useEffect(() => {
    const element = marker.current?.getElement()
    for (const name of ['role', 'tabindex', 'aria-label']) element?.removeAttribute(name)
  })
  return <Marker {...props} ref={marker} />
}
