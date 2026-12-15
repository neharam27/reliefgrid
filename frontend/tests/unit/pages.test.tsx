import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { MemoryRouter, Route, Routes } from 'react-router'
import { beforeEach, describe, expect, it } from 'vitest'
import { buildPatch } from '@/features/coordinator/DetailDrawer'
import { statusGroups } from '@/features/coordinator/StatsTab'
import { Component as Login, safeNext } from '@/features/auth/LoginPage'
import { useAuth } from '@/features/auth/store'
import { reportSchema, toSubmission } from '@/features/report/ReportPage'
import { position } from '@/features/track/TrackPage'
import { makeDetail } from '../factories'
import { server } from '../server'

const config = {
  demo_mode: true,
  demo_password: 'demo-password',
  demo_accounts: [{ login: 'coord@demo', label: 'Coordinator' }],
}
const user = {
  id: 'u1',
  name: 'Asha',
  phone: '+919000000001',
  email: null,
  role: 'coordinator',
  organization_id: null,
}

function renderLogin(url = '/login') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[url]}>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route path="/coord" element={<p>dashboard</p>} />
          <Route path="/somewhere" element={<p>somewhere</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeEach(() => useAuth.getState().clear())

describe('login page', () => {
  it('asks for what is missing before calling the server', async () => {
    server.use(
      http.get('*/api/v1/public/config', () => HttpResponse.json({ ...config, demo_mode: false })),
    )
    renderLogin()
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByText('Enter your phone number or email')).toBeInTheDocument()
  })

  it('shows the server message when the password is wrong', async () => {
    server.use(
      http.get('*/api/v1/public/config', () => HttpResponse.json({ ...config, demo_mode: false })),
      http.post('*/api/v1/auth/login', () =>
        HttpResponse.json(
          {
            type: 'x/unauthorized',
            title: 'x',
            status: 401,
            detail: 'Wrong phone, email or password.',
          },
          { status: 401 },
        ),
      ),
    )
    renderLogin()
    await userEvent.type(screen.getByLabelText('Phone number or email'), 'a@b.c')
    await userEvent.type(screen.getByLabelText('Password'), 'nope')
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Wrong phone, email or password.')
  })

  it('offers demo accounts in demo mode and signs straight in with one', async () => {
    server.use(
      http.get('*/api/v1/public/config', () => HttpResponse.json(config)),
      http.post('*/api/v1/auth/login', async ({ request }) => {
        const body = (await request.json()) as { login: string; password: string }
        return body.login === 'coord@demo' && body.password === 'demo-password'
          ? HttpResponse.json({ access_token: 't', user })
          : new HttpResponse(null, { status: 401 })
      }),
    )
    renderLogin()
    await userEvent.click(await screen.findByRole('button', { name: 'Coordinator' }))
    expect(await screen.findByText('dashboard')).toBeInTheDocument()
  })

  it('hides demo accounts when demo mode is off', async () => {
    server.use(
      http.get('*/api/v1/public/config', () =>
        HttpResponse.json({ demo_mode: false, demo_password: null, demo_accounts: [] }),
      ),
    )
    renderLogin()
    await waitFor(() => expect(screen.getByRole('button', { name: 'Sign in' })).toBeInTheDocument())
    expect(screen.queryByText('Demo accounts')).not.toBeInTheDocument()
  })

  it('returns to the page that asked for sign-in, but never to another site', () => {
    expect(safeNext('/coord?tab=review')).toBe('/coord?tab=review')
    expect(safeNext('//evil.example')).toBeNull()
    expect(safeNext('https://evil.example')).toBeNull()
    expect(safeNext('/\\evil.example')).toBeNull()
    expect(safeNext(null)).toBeNull()
  })
})

describe('report form', () => {
  const values = {
    description: ' Water rising ',
    need_types: ['rescue'],
    people_count: '3',
    vulnerable: [],
    water_level: '',
    location_text: '',
    name: '',
    phone: '+91 90000 00042',
  }

  it('sends only what was answered', () => {
    expect(toSubmission(values, null)).toEqual({
      description: 'Water rising',
      phone: '+91 90000 00042',
      need_types: ['rescue'],
      vulnerable: [],
      people_count: 3,
    })
    expect(
      toSubmission(
        { ...values, location_text: 'Velachery', water_level: 'chest' },
        { lat: 12.9, lng: 80.2 },
      ),
    ).toMatchObject({ location_text: 'Velachery', water_level: 'chest', lat: 12.9, lng: 80.2 })
  })

  it.each([
    [{ description: 'hi' }, 'description'],
    [{ phone: '12345' }, 'phone'],
    [{ people_count: 'many' }, 'people_count'],
  ])('refuses %j', (bad, field) => {
    const result = reportSchema.safeParse({ ...values, ...bad })
    expect(result.success).toBe(false)
    expect(result.error?.issues[0]?.path[0]).toBe(field)
  })
})

describe('editing a request', () => {
  const request = makeDetail({ urgency: 'medium', people_count: 2, need_types: ['food'] })
  const form = {
    urgency: 'medium' as const,
    need_types: ['food'],
    vulnerable: [],
    people_count: '2',
    water_level: '',
    description: 'Water in the house',
    location_text: '',
    area: 'Velachery',
    contact_phone: '',
  }

  it('sends nothing when nothing changed', () => {
    expect(buildPatch(request, form, { lat: request.lat ?? 0, lng: request.lng ?? 0 })).toEqual({})
  })

  it('sends only the changed fields, with a moved pin as lat and lng', () => {
    expect(
      buildPatch(
        request,
        { ...form, urgency: 'critical', people_count: '' },
        { lat: 13, lng: 80.3 },
      ),
    ).toEqual({ urgency: 'critical', people_count: null, lat: 13, lng: 80.3 })
  })
})

describe('small pieces of logic', () => {
  it('groups nine statuses into six for the donut', () => {
    const groups = statusGroups([
      { label: 'claimed', count: 2 },
      { label: 'en_route', count: 1 },
      { label: 'on_site', count: 1 },
      { label: 'rejected', count: 3 },
      { label: 'merged', count: 1 },
      { label: 'open', count: 5 },
    ])
    expect(groups).toHaveLength(6)
    expect(groups.find((g) => g.label === 'In progress')?.count).toBe(4)
    expect(groups.find((g) => g.label === 'Rejected or merged')?.count).toBe(4)
  })

  it('places each public status on the tracking timeline', () => {
    expect(position('received')).toBe(0)
    expect(position('resolved')).toBe(7)
    expect(position('could_not_reach')).toBe(-1)
  })
})
