/** What the AI based each field on, shown against the message the person wrote. */

export const EVIDENCE_FIELD: Record<string, { label: string; mark: string }> = {
  location_text: { label: 'Place', mark: 'bg-accent/30 border-accent' },
  need_types: { label: 'Need', mark: 'bg-high/30 border-high' },
  vulnerable: { label: 'Vulnerable', mark: 'bg-critical/30 border-critical' },
  people_count: { label: 'People', mark: 'bg-low/30 border-low' },
  water_level: { label: 'Water', mark: 'bg-medium/30 border-medium' },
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

export const REVIEW_REASON: Record<string, { label: string; hint: string }> = {
  critical: {
    label: 'Critical',
    hint: 'Critical requests always get a coordinator’s eyes before they go out.',
  },
  low_ai_confidence: {
    label: 'Unsure of the message',
    hint: 'The AI was not confident it understood, or found no need in the text.',
  },
  no_location: { label: 'No location', hint: 'No place could be found. Add a pin to approve.' },
  low_geocode_confidence: {
    label: 'Location uncertain',
    hint: 'A place was found but the match is weak. Check the pin.',
  },
  outside_service_area: {
    label: 'Outside Chennai',
    hint: 'The pin is far from the city. Check it with the person before sending anyone.',
  },
  possible_duplicate: {
    label: 'Possible duplicate',
    hint: 'Close to and worded like a report that is already on the board.',
  },
  possible_spam: { label: 'Possible spam', hint: 'Looks like a forwarded message or an advert.' },
}

export const reviewReason = (key: string) => REVIEW_REASON[key] ?? { label: key, hint: '' }

export const GEOCODE_SOURCE: Record<string, string> = {
  pin: 'Pin placed by the person',
  gazetteer: 'Matched a known place name',
  'gazetteer-fuzzy': 'Matched a place name, spelled differently',
  nominatim: 'Found by OpenStreetMap search',
}
