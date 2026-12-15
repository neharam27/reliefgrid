import { http, HttpResponse } from 'msw'
import { beforeEach, describe, expect, it } from 'vitest'
import { useAuth } from '@/features/auth/store'
import { api, ApiError, unwrap } from '@/lib/api/client'
import { server } from '../server'

const user = {
  id: 'u1',
  name: 'Asha',
  phone: '+919000000001',
  email: null,
  role: 'coordinator',
  organization_id: null,
}

beforeEach(() => useAuth.getState().clear())

describe('the API client', () => {
  it('sends the access token', async () => {
    useAuth.getState().start({ access_token: 'tok', user: user as never })
    server.use(
      http.get('*/api/v1/auth/me', ({ request }) =>
        HttpResponse.json({ ...user, name: request.headers.get('authorization') }),
      ),
    )
    const me = await unwrap(api.GET('/api/v1/auth/me'))
    expect(me.name).toBe('Bearer tok')
  })

  it('refreshes once when the token has expired, then repeats the request', async () => {
    useAuth.getState().start({ access_token: 'old', user: user as never })
    let refreshes = 0
    server.use(
      http.get('*/api/v1/stats/overview', ({ request }) =>
        request.headers.get('authorization') === 'Bearer new'
          ? HttpResponse.json({ ok: true })
          : new HttpResponse(null, { status: 401 }),
      ),
      http.post('*/api/v1/auth/refresh', () => {
        refreshes += 1
        return HttpResponse.json({ access_token: 'new', user })
      }),
    )
    await expect(unwrap(api.GET('/api/v1/stats/overview'))).resolves.toEqual({ ok: true })
    await unwrap(api.GET('/api/v1/stats/overview'))
    expect(refreshes).toBe(1)
    expect(useAuth.getState().accessToken).toBe('new')
  })

  it('shares one refresh between simultaneous requests', async () => {
    useAuth.getState().start({ access_token: 'old', user: user as never })
    let refreshes = 0
    server.use(
      http.get('*/api/v1/camps', ({ request }) =>
        request.headers.get('authorization') === 'Bearer new'
          ? HttpResponse.json([])
          : new HttpResponse(null, { status: 401 }),
      ),
      http.post('*/api/v1/auth/refresh', async () => {
        refreshes += 1
        await new Promise((resolve) => setTimeout(resolve, 20))
        return HttpResponse.json({ access_token: 'new', user })
      }),
    )
    await Promise.all([1, 2, 3].map(() => unwrap(api.GET('/api/v1/camps'))))
    expect(refreshes).toBe(1)
  })

  it('signs out when the refresh token is no good', async () => {
    useAuth.getState().start({ access_token: 'old', user: user as never })
    server.use(
      http.get('*/api/v1/camps', () => new HttpResponse(null, { status: 401 })),
      http.post('*/api/v1/auth/refresh', () => new HttpResponse(null, { status: 401 })),
    )
    await expect(unwrap(api.GET('/api/v1/camps'))).rejects.toMatchObject({ status: 401 })
    expect(useAuth.getState().status).toBe('signedOut')
  })

  it('turns a problem document into an ApiError', async () => {
    server.use(
      http.get('*/api/v1/camps', () =>
        HttpResponse.json(
          {
            type: 'https://reliefgrid.dev/problems/location-required',
            title: 'x',
            status: 409,
            detail: 'Add a location first.',
          },
          { status: 409 },
        ),
      ),
    )
    const error = await unwrap(api.GET('/api/v1/camps')).catch((e: unknown) => e)
    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({
      status: 409,
      slug: 'location-required',
      message: 'Add a location first.',
    })
  })

  it('reports an unreachable server as status 0', async () => {
    server.use(http.get('*/api/v1/camps', () => HttpResponse.error()))
    await expect(unwrap(api.GET('/api/v1/camps'))).rejects.toMatchObject({ status: 0 })
  })
})
