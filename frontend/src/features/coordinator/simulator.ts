/** The steps a simulated message goes through, as the worker reports them. */
import { create } from 'zustand'
import i18n from '@/lib/i18n'
import type { HelpRequest } from '@/lib/api/types'
import type { LiveEvent } from '@/lib/ws'

export const STEPS = [
  {
    key: 'received',
    get label() {
      return i18n.t('sim.steps.received')
    },
  },
  {
    key: 'extracted',
    get label() {
      return i18n.t('sim.steps.extracted')
    },
  },
  {
    key: 'geocoded',
    get label() {
      return i18n.t('sim.steps.geocoded')
    },
  },
  {
    key: 'scored',
    get label() {
      return i18n.t('sim.steps.scored')
    },
  },
  {
    key: 'deduped',
    get label() {
      return i18n.t('sim.steps.deduped')
    },
  },
  {
    key: 'routed',
    get label() {
      return i18n.t('sim.steps.routed')
    },
  },
] as const

export type StepKey = (typeof STEPS)[number]['key']

export interface StepReport {
  step: StepKey
  detail: Record<string, unknown>
}

interface Run {
  steps: StepReport[]
  requestId: string | null
}

const KEEP_RUNS = 20

interface SimulatorState {
  /** Every run heard about, by trace id: steps can arrive before the send has returned. */
  runs: Record<string, Run>
  active: string | null
  start: (traceId: string) => void
  clear: () => void
  recordStep: (event: LiveEvent) => void
  recordRequest: (event: LiveEvent, request: HelpRequest) => void
}

const known = new Set<string>(STEPS.map((s) => s.key))

function remember(runs: Record<string, Run>, traceId: string, change: (run: Run) => Run) {
  const next = { ...runs, [traceId]: change(runs[traceId] ?? { steps: [], requestId: null }) }
  return Object.fromEntries(Object.entries(next).slice(-KEEP_RUNS)) // oldest first, so drop those
}

export const useSimulator = create<SimulatorState>()((set) => ({
  runs: {},
  active: null,
  start: (traceId) => set({ active: traceId }),
  clear: () => set({ active: null }),
  recordStep: (event) => {
    const data = event.data as { step?: string; detail?: Record<string, unknown> } | undefined
    if (!event.trace_id || !data?.step || !known.has(data.step)) return
    const report: StepReport = { step: data.step as StepKey, detail: data.detail ?? {} }
    set((s) => ({
      runs: remember(s.runs, event.trace_id as string, (run) => ({
        ...run,
        steps: [...run.steps.filter((x) => x.step !== report.step), report],
      })),
    }))
  },
  recordRequest: (event, request) => {
    if (event.type !== 'request.created' || !event.trace_id) return
    set((s) => ({
      runs: remember(s.runs, event.trace_id as string, (run) => ({
        ...run,
        requestId: request.id,
      })),
    }))
  },
}))

const READABLE = new Set([
  'critical',
  'low_ai_confidence',
  'no_location',
  'low_geocode_confidence',
  'outside_service_area',
  'possible_duplicate',
  'possible_spam',
])

const reason = (key: string) => (READABLE.has(key) ? i18n.t(`sim.reasons.${key}`) : key)

/** One line saying what a step found. */
export function describeStep({ step, detail }: StepReport): string {
  const t = i18n.t.bind(i18n)
  switch (step) {
    case 'received':
      return t('sim.found.received')
    case 'extracted':
      return detail['spam']
        ? t('sim.found.spam')
        : t('sim.found.extracted', { provider: String(detail['provider'] ?? 'AI') })
    case 'geocoded':
      return detail['found'] ? t('sim.found.located') : t('sim.found.notLocated')
    case 'scored':
      return t('sim.found.scored', { urgency: String(detail['urgency'] ?? '?') })
    case 'deduped': {
      const similarity = detail['similarity']
      if (!detail['duplicate']) return t('sim.found.newIncident')
      return typeof similarity === 'number'
        ? t('sim.found.duplicateAlike', { percent: Math.round(similarity * 100) })
        : t('sim.found.duplicate')
    }
    case 'routed': {
      const reasons = Array.isArray(detail['reasons']) ? (detail['reasons'] as string[]) : []
      if (detail['status'] === 'open') return t('sim.found.open')
      return reasons.length
        ? t('sim.found.heldFor', { reasons: reasons.map(reason).join(', ') })
        : t('sim.found.held')
    }
  }
}
