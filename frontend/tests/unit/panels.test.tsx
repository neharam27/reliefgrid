import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import type { ReactNode } from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ClusterPanel } from '@/features/coordinator/ClusterPanel'
import { ExplainPanel } from '@/features/coordinator/ExplainPanel'
import { SmsSimulator } from '@/features/coordinator/SmsSimulator'
import { describeStep, useSimulator } from '@/features/coordinator/simulator'
import { Toasts } from '@/features/coordinator/toast'
import type { ClusterMember } from '@/lib/api/types'
import { makeDetail } from '../factories'
import { server } from '../server'

// A map needs WebGL, which the test browser does not have. The panels are what is under test.
vi.mock('@/components/map/MapView', () => ({
  CHENNAI: { latitude: 13, longitude: 80, zoom: 11 },
  MapView: ({ children }: { children?: ReactNode }) => <div data-testid="map">{children}</div>,
}))
vi.mock('react-map-gl/maplibre', () => ({
  Marker: ({ children }: { children?: ReactNode }) => <div data-testid="marker">{children}</div>,
  Source: ({ children }: { children?: ReactNode }) => <>{children}</>,
  Layer: () => null,
  Map: () => null,
}))
vi.mock('@/components/map/PinPicker', () => ({
  PinPicker: ({ onChange }: { onChange: (pin: { lat: number; lng: number }) => void }) => (
    <button onClick={() => onChange({ lat: 13.01, lng: 80.25 })}>move the pin</button>
  ),
}))

function wrap(ui: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  return render(
    <QueryClientProvider client={client}>
      {ui}
      <Toasts />
    </QueryClientProvider>,
  )
}

const member = (over: Partial<ClusterMember>): ClusterMember => ({
  id: 'm',
  status: 'needs_review',
  is_primary: false,
  area: 'Kotturpuram',
  summary_en: 'Elderly man stuck',
  created_at: '2026-12-14T10:00:00Z',
  lat: 13,
  lng: 80.24,
  people_count: null,
  vulnerable: [],
  similarity: 0.9,
  ...over,
})

describe('ExplainPanel', () => {
  const request = makeDetail({
    description: 'Velachery 3rd st water chest level, paati 2nd floor',
    ai_evidence: { location_text: ['velachery'], vulnerable: ['paati'] },
    ai_confidence: 0.72,
    geocode_confidence: 0.75,
    geocode_source: 'gazetteer',
    urgency_reasons: ['R2: water at chest level or above'],
    review_reasons: ['critical', 'possible_duplicate'],
  })

  it('highlights what the AI quoted, and says why it asked for a person', () => {
    wrap(<ExplainPanel request={request} />)
    const marks = screen.getAllByText(/velachery|paati/i, { selector: 'mark' })
    expect(marks.map((m) => m.dataset['field'])).toEqual(['location_text', 'vulnerable'])
    expect(screen.getByRole('meter', { name: 'Understanding of the message' })).toHaveAttribute(
      'aria-valuenow',
      '72',
    )
    expect(screen.getByText('Matched a known place name')).toBeInTheDocument()
    const urgency = screen.getByRole('list', { name: 'Why this urgency' })
    expect(within(urgency).getByText(/R2: water at chest/)).toBeInTheDocument()
    const review = screen.getByRole('list', { name: 'Why it needs review' })
    expect(within(review).getByText('Critical')).toBeInTheDocument()
    expect(within(review).getByText('Possible duplicate')).toBeInTheDocument()
  })

  it('still shows the message when nothing was quoted', () => {
    wrap(<ExplainPanel request={{ ...request, ai_evidence: null }} />)
    expect(screen.getByText(/did not quote any words/)).toBeInTheDocument()
    expect(screen.getByText(/paati 2nd floor/)).toBeInTheDocument()
  })

  it('moves the pin and saves it with the version it read', async () => {
    let sent: unknown
    server.use(
      http.patch('*/api/v1/requests/:id', async ({ request: r }) => {
        sent = await r.json()
        return HttpResponse.json({ ...request, version: 2 })
      }),
    )
    const user = userEvent.setup()
    wrap(<ExplainPanel request={request} />)
    await user.click(screen.getByRole('button', { name: 'Fix location' }))
    await user.click(screen.getByRole('button', { name: 'move the pin' }))
    await user.click(screen.getByRole('button', { name: 'Save location' }))
    await waitFor(() => expect(sent).toEqual({ version: 1, lat: 13.01, lng: 80.25 }))
    expect(await screen.findByText('Location corrected.')).toBeInTheDocument()
  })
})

describe('ClusterPanel', () => {
  const cluster = [
    member({ id: 'p', is_primary: true, status: 'open', similarity: 1 }),
    member({ id: 'a', created_at: '2026-12-14T10:04:00Z', similarity: 0.91 }),
    member({ id: 'b', created_at: '2026-12-14T11:10:00Z', similarity: 0.87, area: 'Adyar' }),
    member({ id: 'c', status: 'merged', similarity: 0.95 }),
  ]
  const request = makeDetail({ id: 'a', cluster_id: 'c1', is_primary: false, cluster })

  it('lists every report with how alike it is and when it came', () => {
    wrap(<ClusterPanel request={request} />)
    const rows = screen.getAllByTestId('cluster-member')
    expect(rows).toHaveLength(4)
    expect(within(rows[1] as HTMLElement).getByText('91% alike')).toBeInTheDocument()
    expect(within(rows[1] as HTMLElement).getByText('+4 min')).toBeInTheDocument()
    expect(within(rows[2] as HTMLElement).getByText('+1 h 10 min')).toBeInTheDocument()
    expect(within(rows[1] as HTMLElement).getByText(/this one/)).toBeInTheDocument()
    expect(screen.getAllByTestId('marker')).toHaveLength(4)
  })

  it('shows nothing for a request that is not in a cluster', () => {
    wrap(<ClusterPanel request={makeDetail({ cluster: [] })} />)
    expect(screen.queryByTestId('cluster-panel')).not.toBeInTheDocument()
  })

  it('merges the selected reports into the cluster', async () => {
    const merged: string[] = []
    server.use(
      http.post('*/api/v1/requests/:id/merge', async ({ params, request: r }) => {
        merged.push(String(params['id']))
        expect(await r.json()).toMatchObject({ target_cluster_id: 'c1' })
        return HttpResponse.json(makeDetail({ id: String(params['id']), status: 'merged' }))
      }),
    )
    const user = userEvent.setup()
    wrap(<ClusterPanel request={request} />)
    expect(screen.getByRole('button', { name: /Merge selected \(0\)/ })).toBeDisabled()
    await user.click(screen.getByRole('checkbox', { name: /report from Adyar/ }))
    await user.click(screen.getByRole('button', { name: 'Merge selected (1)' }))
    await waitFor(() => expect(merged).toEqual(['b']))
    expect(await screen.findByText('Merged into the primary report.')).toBeInTheDocument()
  })

  it('merges every unfinished duplicate with "merge all"', async () => {
    const merged: string[] = []
    server.use(
      http.post('*/api/v1/requests/:id/merge', ({ params }) => {
        merged.push(String(params['id']))
        return HttpResponse.json(makeDetail({ id: String(params['id']), status: 'merged' }))
      }),
    )
    const user = userEvent.setup()
    wrap(<ClusterPanel request={request} />)
    await user.click(screen.getByRole('button', { name: 'Merge all (2)' }))
    await waitFor(() => expect(merged).toEqual(['a', 'b']))
    expect(await screen.findByText('Merged 2 reports.')).toBeInTheDocument()
  })

  it('takes a report out of the cluster, and says when the server refuses', async () => {
    const split: string[] = []
    server.use(
      http.post('*/api/v1/requests/:id/not-duplicate', ({ params }) => {
        split.push(String(params['id']))
        return HttpResponse.json(
          { type: '/problems/invalid-transition', title: 'x', detail: 'Not possible.' },
          { status: 409 },
        )
      }),
    )
    const user = userEvent.setup()
    wrap(<ClusterPanel request={request} />)
    await user.click(screen.getByRole('button', { name: /Not a duplicate: the report from Adyar/ }))
    await waitFor(() => expect(split).toEqual(['b']))
    expect(await screen.findByText('Not possible.')).toBeInTheDocument()
  })

  it('offers no way back for a merge that is done', () => {
    wrap(<ClusterPanel request={request} />)
    const merged = screen.getAllByTestId('cluster-member')[3] as HTMLElement
    expect(within(merged).queryByRole('button')).not.toBeInTheDocument()
  })
})

describe('simulator steps', () => {
  beforeEach(() => useSimulator.setState({ runs: {}, active: null }))
  const step = (trace: string, name: string, detail = {}) => ({
    type: 'pipeline.step',
    trace_id: trace,
    data: { step: name, detail },
  })

  it('keeps each run apart and ignores steps it does not know', () => {
    const { recordStep } = useSimulator.getState()
    recordStep(step('t1', 'received'))
    recordStep(step('t2', 'received'))
    recordStep(step('t1', 'extracted', { provider: 'fake' }))
    recordStep(step('t1', 'teleported'))
    const { runs } = useSimulator.getState()
    expect(runs['t1']?.steps.map((s) => s.step)).toEqual(['received', 'extracted'])
    expect(runs['t2']?.steps).toHaveLength(1)
  })

  it('counts a repeated step once', () => {
    const { recordStep } = useSimulator.getState()
    recordStep(step('t1', 'scored', { urgency: 'high' }))
    recordStep(step('t1', 'scored', { urgency: 'critical' }))
    expect(useSimulator.getState().runs['t1']?.steps).toHaveLength(1)
  })

  it('remembers the request a run made', () => {
    useSimulator
      .getState()
      .recordRequest({ type: 'request.created', trace_id: 't1' }, makeDetail({ id: 'r1' }))
    useSimulator
      .getState()
      .recordRequest({ type: 'request.updated', trace_id: 't2' }, makeDetail({ id: 'r2' }))
    expect(useSimulator.getState().runs['t1']?.requestId).toBe('r1')
    expect(useSimulator.getState().runs['t2']).toBeUndefined()
  })

  it('describes what each step found', () => {
    expect(describeStep({ step: 'deduped', detail: { duplicate: true, similarity: 0.92 } })).toBe(
      'Same incident as an earlier report (92% alike)',
    )
    expect(describeStep({ step: 'deduped', detail: { duplicate: false } })).toBe('A new incident')
    expect(describeStep({ step: 'routed', detail: { status: 'open', reasons: [] } })).toBe(
      'Open to volunteers',
    )
    expect(
      describeStep({
        step: 'routed',
        detail: { status: 'needs_review', reasons: ['critical', 'no_location'] },
      }),
    ).toBe('Held for review: Critical, no location')
    expect(describeStep({ step: 'extracted', detail: { spam: true } })).toBe('Looks like spam')
  })
})

describe('SmsSimulator', () => {
  beforeEach(() => useSimulator.setState({ runs: {}, active: null }))

  it('sends the message and ticks off each step as it is reported', async () => {
    let sent: unknown
    server.use(
      http.post('*/api/v1/demo/messages', async ({ request }) => {
        sent = await request.json()
        return HttpResponse.json(
          {
            tracking_id: 'x',
            tracking_code: 'RG-1',
            status_url: '/s',
            trace_id: 'sim-1',
          },
          { status: 202 },
        )
      }),
    )
    const user = userEvent.setup()
    wrap(<SmsSimulator onClose={() => undefined} />)
    await user.selectOptions(screen.getByLabelText('A sample message'), '0')
    expect((screen.getByLabelText('Message') as HTMLTextAreaElement).value).toContain('முடிச்சூர்')
    await user.click(screen.getByRole('button', { name: 'Send' }))
    await waitFor(() => expect(sent).toMatchObject({ channel: 'sms', sender: '+91 90000 00099' }))

    const steps = screen.getByRole('list', { name: 'Pipeline steps' })
    expect(
      within(steps)
        .getAllByRole('listitem')
        .filter((li) => li.dataset['done'] === 'true'),
    ).toHaveLength(0)

    act(() => {
      const { recordStep } = useSimulator.getState()
      recordStep({
        type: 'pipeline.step',
        trace_id: 'sim-1',
        data: { step: 'received', detail: {} },
      })
      recordStep({
        type: 'pipeline.step',
        trace_id: 'sim-1',
        data: { step: 'extracted', detail: { provider: 'fake' } },
      })
    })
    await waitFor(() =>
      expect(
        within(steps)
          .getAllByRole('listitem')
          .filter((li) => li.dataset['done'] === 'true'),
      ).toHaveLength(2),
    )
    expect(screen.queryByRole('button', { name: 'Open the request' })).not.toBeInTheDocument()
  })

  it('does not send an empty message', async () => {
    const user = userEvent.setup()
    wrap(<SmsSimulator onClose={() => undefined} />)
    await user.clear(screen.getByLabelText('Message'))
    expect(screen.getByRole('button', { name: 'Send' })).toBeDisabled()
  })
})
