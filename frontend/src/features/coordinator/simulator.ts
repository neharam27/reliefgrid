/** The steps a simulated message goes through, as the worker reports them. */
import { create } from 'zustand'
import type { HelpRequest } from '@/lib/api/types'
import type { LiveEvent } from '@/lib/ws'

export const STEPS = [
  { key: 'received', label: 'Received' },
  { key: 'extracted', label: 'Read by the AI' },
  { key: 'geocoded', label: 'Located' },
  { key: 'scored', label: 'Urgency scored' },
  { key: 'deduped', label: 'Checked for duplicates' },
  { key: 'routed', label: 'Routed' },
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

const READABLE: Record<string, string> = {
  critical: 'Critical',
  low_ai_confidence: 'unsure of the message',
  no_location: 'no location',
  low_geocode_confidence: 'location uncertain',
  outside_service_area: 'outside Chennai',
  possible_duplicate: 'possible duplicate',
  possible_spam: 'possible spam',
}

/** One line saying what a step found. */
export function describeStep({ step, detail }: StepReport): string {
  switch (step) {
    case 'received':
      return 'Stored and queued'
    case 'extracted':
      return detail['spam']
        ? 'Looks like spam'
        : `Needs, people and place read (${String(detail['provider'] ?? 'AI')})`
    case 'geocoded':
      return detail['found'] ? 'Found on the map' : 'No place found'
    case 'scored':
      return `Urgency ${String(detail['urgency'] ?? '?')}, by fixed rules`
    case 'deduped': {
      const similarity = detail['similarity']
      return detail['duplicate']
        ? `Same incident as an earlier report${typeof similarity === 'number' ? ` (${Math.round(similarity * 100)}% alike)` : ''}`
        : 'A new incident'
    }
    case 'routed': {
      const reasons = Array.isArray(detail['reasons']) ? (detail['reasons'] as string[]) : []
      return detail['status'] === 'open'
        ? 'Open to volunteers'
        : `Held for review${reasons.length ? `: ${reasons.map((r) => READABLE[r] ?? r).join(', ')}` : ''}`
    }
  }
}
