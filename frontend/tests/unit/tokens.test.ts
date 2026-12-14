/** Every text colour must be readable (WCAG AA, 4.5:1) on every surface it sits on. */
import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'

const css = readFileSync('src/styles/tokens.css', 'utf8')

function theme(name: string): Record<string, string> {
  const block = css.split(`:root[data-theme='${name}']`)[1]?.split('}')[0] ?? ''
  return Object.fromEntries(
    [...block.matchAll(/--([\w-]+):\s*(#[0-9a-f]{6})/g)].map((m) => [m[1], m[2]]),
  )
}

function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
  }) as [number, number, number]
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

const contrast = (a: string, b: string) => {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number]
  return (hi + 0.05) / (lo + 0.05)
}

describe.each(['command', 'field'])('%s theme', (name) => {
  const colors = theme(name)
  const inks = [
    'text',
    'text-dim',
    'accent',
    'danger-ink',
    'critical-ink',
    'high-ink',
    'medium-ink',
    'low-ink',
  ]

  it.each(inks)('%s is readable on both surfaces', (ink) => {
    for (const surface of ['bg', 'bg-elev']) {
      expect(contrast(colors[ink]!, colors[surface]!)).toBeGreaterThanOrEqual(4.5)
    }
  })

  it('has readable text on the accent colour', () => {
    expect(contrast(colors['accent-ink']!, colors['accent']!)).toBeGreaterThanOrEqual(4.5)
  })
})
