/** What the AI based each field on, shown against the message the person wrote. */

import i18n from '@/lib/i18n'

export const EVIDENCE_FIELD: Record<string, { label: string; mark: string }> = {
  location_text: {
    get label() {
      return i18n.t('evidence.place')
    },
    mark: 'bg-accent/30 border-accent',
  },
  need_types: {
    get label() {
      return i18n.t('evidence.need')
    },
    mark: 'bg-high/30 border-high',
  },
  vulnerable: {
    get label() {
      return i18n.t('evidence.vulnerable')
    },
    mark: 'bg-critical/30 border-critical',
  },
  people_count: {
    get label() {
      return i18n.t('evidence.people')
    },
    mark: 'bg-low/30 border-low',
  },
  water_level: {
    get label() {
      return i18n.t('evidence.water')
    },
    mark: 'bg-medium/30 border-medium',
  },
}

export interface Segment {
  text: string
  /** The field this stretch is evidence for, or null for plain text. */
  field: string | null
}

const norm = (text: string) => text.normalize('NFC')

/**
 * Splits `text` into plain and highlighted stretches. A quote that is not in the text is
 * skipped, never invented, and where two quotes overlap the earlier field keeps the words.
 */
export function highlightSegments(
  text: string,
  evidence: Record<string, string[]> | null | undefined,
): Segment[] {
  const source = norm(text)
  const lower = source.toLowerCase()
  const spans: { start: number; end: number; field: string }[] = []
  for (const [field, quotes] of Object.entries(evidence ?? {})) {
    if (!(field in EVIDENCE_FIELD)) continue
    for (const quote of quotes) {
      const needle = norm(quote).trim().toLowerCase()
      if (!needle) continue
      const start = lower.indexOf(needle)
      if (start >= 0) spans.push({ start, end: start + needle.length, field })
    }
  }
  spans.sort((a, b) => a.start - b.start || b.end - a.end)

  const segments: Segment[] = []
  let at = 0
  for (const span of spans) {
    if (span.start < at) continue // overlaps words already taken
    if (span.start > at) segments.push({ text: source.slice(at, span.start), field: null })
    segments.push({ text: source.slice(span.start, span.end), field: span.field })
    at = span.end
  }
  if (at < source.length) segments.push({ text: source.slice(at), field: null })
  return segments.length ? segments : [{ text: source, field: null }]
}

const REVIEW_REASONS = new Set([
  'critical',
  'low_ai_confidence',
  'no_location',
  'low_geocode_confidence',
  'outside_service_area',
  'possible_duplicate',
  'possible_spam',
])

/** Why a request waits for a person, in the current language. Unknown keys read as themselves. */
export const reviewReason = (key: string) =>
  REVIEW_REASONS.has(key)
    ? { label: i18n.t(`reasons.${key}.label`), hint: i18n.t(`reasons.${key}.hint`) }
    : { label: key, hint: '' }

/** Where a location came from, in the current language. */
export const geocodeSource = (source: string): string | null =>
  ['pin', 'gazetteer', 'gazetteer-fuzzy', 'nominatim'].includes(source)
    ? i18n.t(`geocode.${source}`)
    : null
