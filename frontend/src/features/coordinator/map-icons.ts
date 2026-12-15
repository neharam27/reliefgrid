/** Urgency markers drawn in code, so they are ready the moment the map asks for them. */
import type { Urgency } from '@/lib/domain'
import { URGENCY } from '@/lib/domain'

// The icon shapes from the design system (Siren, AlertTriangle, Clock, Info), as SVG paths.
const GLYPHS: Record<Urgency, string[]> = {
  critical: [
    'M7 18v-6a5 5 0 1 1 10 0v6',
    'M5 21a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-1a2 2 0 0 0-2-2H7a2 2 0 0 0-2 2z',
    'M12 2v1M2 12h1M21 12h1M4.9 4.9l.7.7M19.1 4.9l-.7.7',
  ],
  high: [
    'm21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3',
    'M12 9v4M12 17h.01',
  ],
  medium: ['M12 6v6l4 2'],
  low: ['M12 16v-4M12 8h.01'],
}

const SIZE = 56 // drawn at 2x, shown at 28 px

export function drawUrgencyIcon(urgency: Urgency): ImageData {
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = SIZE
  const ctx = canvas.getContext('2d')
  if (!ctx) throw new Error('canvas is unavailable')

  ctx.beginPath()
  ctx.arc(SIZE / 2, SIZE / 2, SIZE / 2 - 3, 0, Math.PI * 2)
  ctx.fillStyle = URGENCY[urgency].color
  ctx.fill()
  ctx.lineWidth = 3
  ctx.strokeStyle = '#ffffff' // a ring that lifts it off any basemap
  ctx.stroke()

  const scale = (SIZE * 0.56) / 24
  ctx.translate(SIZE / 2 - 12 * scale, SIZE / 2 - 12 * scale)
  ctx.scale(scale, scale)
  ctx.lineWidth = 2.6
  ctx.lineCap = ctx.lineJoin = 'round'
  ctx.strokeStyle = urgency === 'medium' ? '#1a1300' : '#ffffff' // dark on yellow
  for (const path of GLYPHS[urgency]) ctx.stroke(new Path2D(path))
  return ctx.getImageData(0, 0, SIZE, SIZE)
}

export const imageName = (urgency: Urgency) => `urgency-${urgency}`
export const ICON_RATIO = 2
