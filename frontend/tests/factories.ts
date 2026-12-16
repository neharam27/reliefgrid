import type { HelpRequest, RequestDetail } from '@/lib/api/types'

let counter = 0

export function makeRequest(overrides: Partial<HelpRequest> = {}): HelpRequest {
  counter += 1
  return {
    id: `00000000-0000-4000-8000-${String(counter).padStart(12, '0')}`,
    status: 'open',
    urgency: 'medium',
    urgency_reasons: [],
    need_types: ['food'],
    vulnerable: [],
    people_count: null,
    water_level: null,
    description: 'Water in the house',
    summary_en: null,
    location_text: null,
    area: 'Velachery',
    lat: 12.98,
    lng: 80.21,
    geocode_confidence: 1,
    ai_confidence: null,
    ai_evidence: null,
    geocode_source: null,
    contact_phone: null,
    review_reasons: [],
    is_spam: false,
    is_primary: true,
    cluster_id: null,
    claimed_by: null,
    claimed_at: null,
    resolved_at: null,
    version: 1,
    created_at: '2026-12-14T10:00:00Z',
    updated_at: '2026-12-14T10:00:00Z',
    distance_m: null,
    ...overrides,
  }
}

export const makeDetail = (overrides: Partial<RequestDetail> = {}): RequestDetail => ({
  ...makeRequest(),
  claimed_by_name: null,
  cluster: [],
  history: [],
  ...overrides,
})
