import { describe, expect, it } from 'vitest'
import { highlightSegments, reviewReason } from '@/features/coordinator/evidence'

const joined = (segments: { text: string }[]) => segments.map((s) => s.text).join('')

describe('highlightSegments', () => {
  it('marks each quote with its field and keeps every word of the message', () => {
    const text = 'Velachery 3rd st water chest level, paati 2nd floor'
    const segments = highlightSegments(text, {
      location_text: ['velachery'],
      water_level: ['chest level'],
      vulnerable: ['paati'],
    })
    expect(joined(segments)).toBe(text)
    expect(segments.filter((s) => s.field).map((s) => [s.text, s.field])).toEqual([
      ['Velachery', 'location_text'],
      ['chest level', 'water_level'],
      ['paati', 'vulnerable'],
    ])
  })

  it('finds Tamil script', () => {
    const text = 'முடிச்சூர் லட்சுமி நகர், 5 பேர் மாடியில் சிக்கியுள்ளோம்'
    const segments = highlightSegments(text, {
      location_text: ['முடிச்சூர்'],
      people_count: ['5 பேர்'],
    })
    expect(segments.filter((s) => s.field).map((s) => s.text)).toEqual(['முடிச்சூர்', '5 பேர்'])
    expect(joined(segments)).toBe(text)
  })

  it('skips quotes that are not in the text, and fields it does not know', () => {
    const segments = highlightSegments('water please', {
      need_types: ['food'],
      mood: ['water'],
    })
    expect(segments).toEqual([{ text: 'water please', field: null }])
  })

  it('lets the first quote keep words that two quotes share', () => {
    const segments = highlightSegments('boat at Adyar bridge', {
      location_text: ['Adyar bridge'],
      need_types: ['bridge'],
    })
    expect(segments.filter((s) => s.field)).toEqual([
      { text: 'Adyar bridge', field: 'location_text' },
    ])
  })

  it('handles no evidence at all', () => {
    expect(highlightSegments('hello', null)).toEqual([{ text: 'hello', field: null }])
    expect(highlightSegments('', {})).toEqual([{ text: '', field: null }])
  })
})

describe('reviewReason', () => {
  it('explains the known reasons and passes unknown ones through', () => {
    expect(reviewReason('possible_duplicate').label).toBe('Possible duplicate')
    expect(reviewReason('something_new')).toEqual({ label: 'something_new', hint: '' })
  })
})
