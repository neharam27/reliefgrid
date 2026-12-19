import { describe, expect, it } from 'vitest'
import { matches } from '@/features/coordinator/CommandPalette'
import { supplyName } from '@/features/coordinator/CampsTab'

describe('palette matching', () => {
  const entry =
    'id-1 Pallikaranai Five people including a child trapped upstairs, water at neck level critical'

  it('does not accept letters scattered through a long description', () => {
    expect(matches(entry, 'velach')).toBe(0)
  })

  it('finds an area by a part of its name, in any case', () => {
    expect(matches(entry, 'PALLIK')).toBe(1)
  })

  it('needs every word, in any order', () => {
    expect(matches(entry, 'child critical')).toBe(1)
    expect(matches(entry, 'child boat')).toBe(0)
  })

  it('shows everything when nothing is typed', () => {
    expect(matches(entry, '')).toBe(1)
    expect(matches(entry, '   ')).toBe(1)
  })
})

describe('supply names', () => {
  it('turns inventory keys into words', () => {
    expect(supplyName('water_litres')).toBe('Drinking water (litres)')
    expect(supplyName('blankets')).toBe('Blankets')
    // An item nobody has given a name still reads as words.
    expect(supplyName('baby_food')).toBe('Baby food')
  })
})
