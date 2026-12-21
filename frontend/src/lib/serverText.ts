/** Sentences the server writes and stores in English, said in Tamil on the screen.
 *
 *  In English they are shown exactly as the server wrote them. One that nobody has taught this
 *  file is shown as it is, too. `tests/unit/serverText.test.ts` reads the server's source, so a
 *  new rule or refusal fails the build until it is added here. */
import i18n from '@/lib/i18n'
import type { HelpRequest } from '@/lib/api/types'

const english = () => i18n.language.startsWith('en')

/** "R1: medical need + child and elderly present": why a request got its urgency. */
export function urgencyReason(reason: string): string {
  if (english()) return reason
  if (reason === 'Set by coordinator') return i18n.t('urgencyRules.coordinator')
  const rule = /^(R\d+):/.exec(reason)?.[1]
  if (!rule || !i18n.exists(`urgencyRules.${rule}`)) return reason
  const who = (/\+ (.+) present$/.exec(reason)?.[1] ?? '')
    .split(' and ')
    .map((word) => i18n.t(`vulnerable.${word}`, { defaultValue: word }))
    .join(', ')
  const n = /\((\d+) people\)$/.exec(reason)?.[1] ?? ''
  return `${rule}: ${i18n.t(`urgencyRules.${rule}`, { who, n })}`
}

const REFUSALS: [RegExp, string][] = [
  [/^There is no such task\.$/, 'noTask'],
  [/^That update id is already taken\.$/, 'idTaken'],
  [/^This task was reassigned to (.+)\.$/, 'reassigned'],
  [/^This task was merged into another report\.$/, 'merged'],
  [/^A coordinator closed this task\.$/, 'closed'],
  [/^This task was released and you no longer hold it\.$/, 'released'],
  [/^This task is already (.+)\.$/, 'already'],
  [/^The task kept changing\. Try again\.$/, 'keptChanging'],
  [/^The server did not accept this change\.$/, 'notAccepted'],
]

/** Why the server would not apply a change made on a volunteer's phone. */
export function syncReason(reason: string): string {
  if (english()) return reason
  for (const [pattern, key] of REFUSALS) {
    const match = pattern.exec(reason)
    if (!match) continue
    const value = match[1] ?? ''
    const status = value.replace(/ /g, '_') as HelpRequest['status']
    return i18n.t(`refused.${key}`, {
      name: value,
      status: i18n.t(`status.${status}`, { defaultValue: value }),
    })
  }
  return reason
}
