import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { TimeAgo } from '@/components/feedback'
import { ConfidenceBar } from '@/components/metrics'
import { NeedIcons, UrgencyBadge } from '@/components/urgency'
import { formatDistance, formatDuration, timeAgo } from '@/lib/format'

describe('UrgencyBadge', () => {
  it.each(['critical', 'high', 'medium', 'low'] as const)(
    'shows an icon and the word for %s',
    (u) => {
      const { container } = render(<UrgencyBadge urgency={u} />)
      expect(container.textContent?.toLowerCase()).toBe(u)
      expect(container.querySelector('svg')).toHaveAttribute('aria-hidden', 'true')
    },
  )
})

describe('NeedIcons', () => {
  it('names each need for screen readers and skips unknown ones', () => {
    const { container } = render(<NeedIcons needs={['rescue', 'teleport']} />)
    expect(screen.getByText('Rescue')).toHaveClass('sr-only')
    expect(container.querySelectorAll('svg')).toHaveLength(1)
  })
})

describe('ConfidenceBar', () => {
  it.each([
    [0.59, 'low', '59%'],
    [0.6, 'fair', '60%'],
    [0.79, 'fair', '79%'],
    [0.8, 'good', '80%'],
  ])('rates %s as %s', (value, level, text) => {
    const { container } = render(<ConfidenceBar label="Location" value={value} />)
    expect(container.firstChild).toHaveAttribute('data-level', level)
    expect(screen.getByText(text)).toBeInTheDocument()
  })

  it('says when nothing was assessed', () => {
    render(<ConfidenceBar label="Location" value={null} />)
    expect(screen.getByText('not assessed')).toBeInTheDocument()
  })
})

describe('time and distance', () => {
  const now = Date.parse('2026-12-14T12:00:00Z')

  it.each([
    ['2026-12-14T12:00:30Z', 'just now'],
    ['2026-12-14T11:59:48Z', '12s ago'],
    ['2026-12-14T11:55:00Z', '5m ago'],
    ['2026-12-14T09:00:00Z', '3h ago'],
    ['2026-12-12T12:00:00Z', '2d ago'],
  ])('describes %s as %s', (value, expected) => {
    expect(timeAgo(value, now)).toBe(expected)
  })

  it('keeps itself current', () => {
    vi.useFakeTimers({ now })
    render(<TimeAgo value="2026-12-14T11:59:50Z" />)
    expect(screen.getByText('10s ago')).toBeInTheDocument()
    vi.useRealTimers()
  })

  it('formats durations and distances', () => {
    expect([formatDuration(null), formatDuration(45), formatDuration(600)]).toEqual([
      '–',
      '45s',
      '10m',
    ])
    expect([formatDistance(234), formatDistance(2212)]).toEqual(['230 m', '2.2 km'])
  })
})
