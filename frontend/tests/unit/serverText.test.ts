import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { afterAll, describe, expect, it } from 'vitest'
import { setLanguage } from '@/lib/i18n'
import { syncReason, urgencyReason } from '@/lib/serverText'

const source = (path: string) => readFileSync(resolve(__dirname, '../../../backend', path), 'utf-8')
const TAMIL = /[\u0B80-\u0BFF]/
/** Words left in Latin script once the rule number is set aside. */
const english = (text: string) => text.replace(/^R\d+:/, '').match(/[A-Za-z]{2,}/g)

afterAll(() => setLanguage('en'))

describe('what the server writes', () => {
  // Every sentence the rules can produce, filled in as the server would fill it.
  const rules = [...source('ai/urgency_rules.py').matchAll(/f?"(R\d+: [^"]+)"/g)].map((match) =>
    (match[1] ?? '').replace('{_who(vulnerable)}', 'child and elderly').replace(/\{\w+\}/, '12'),
  )
  const service = source('app/sync/service.py')
  const refusals = [...service.matchAll(/(?:reason=|reason = |return )f?"([^"]+\.)"/g)].map(
    (match) =>
      (match[1] ?? '').replace('{name}', 'Meena').replace(/\{current\.status[^}]*\}/, 'on site'),
  )

  it('is found in the source', () => {
    expect(rules).toHaveLength(10)
    expect(refusals.length).toBeGreaterThanOrEqual(8)
  })

  it('is left alone in English', async () => {
    await setLanguage('en')
    for (const rule of rules) expect(urgencyReason(rule)).toBe(rule)
    for (const reason of refusals) expect(syncReason(reason)).toBe(reason)
  })

  it('is said in Tamil, every one', async () => {
    await setLanguage('ta')
    for (const rule of [...rules, 'Set by coordinator']) {
      const said = urgencyReason(rule)
      expect(said, rule).toMatch(TAMIL)
      expect(english(said), `${rule} -> ${said}`).toBeNull()
    }
    for (const reason of refusals) {
      const said = syncReason(reason)
      expect(said, reason).toMatch(TAMIL)
      expect(english(said.replace('Meena', '')), `${reason} -> ${said}`).toBeNull()
    }
  })

  it('shows a sentence nobody has taught it as it is', async () => {
    await setLanguage('ta')
    expect(urgencyReason('R99: something new')).toBe('R99: something new')
    expect(syncReason('Something new.')).toBe('Something new.')
  })
})
