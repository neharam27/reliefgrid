import createClient from 'openapi-fetch'
import { refreshSession } from '@/features/auth/session'
import { useAuth } from '@/features/auth/store'
import type { paths } from './schema'

/** An RFC 7807 problem from the API, or a failure to reach it (status 0). */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly slug: string,
    message: string,
    readonly fields: { loc: (string | number)[]; msg: string }[] = [],
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

/** Sends the access token and, if it has expired, refreshes it and tries once more. */
async function authorisedFetch(request: Request): Promise<Response> {
  const token = useAuth.getState().accessToken
  const again = request.clone() // the body can only be read once
  if (token) request.headers.set('Authorization', `Bearer ${token}`)
  const response = await fetch(request)
  if (response.status !== 401 || !token) return response
  const fresh = await refreshSession()
  if (!fresh) return response
  again.headers.set('Authorization', `Bearer ${fresh}`)
  return fetch(again)
}

export const api = createClient<paths>({
  baseUrl: window.location.origin,
  fetch: authorisedFetch,
})

interface Result<T> {
  data?: T
  error?: unknown
  response: Response
}

/** Turns an openapi-fetch result into the data, or throws an ApiError. */
export async function unwrap<T>(call: Promise<Result<T>>): Promise<T> {
  let result: Result<T>
  try {
    result = await call
  } catch {
    throw new ApiError(0, 'network', 'Could not reach the server. Check your connection.')
  }
  if (result.response.ok) return result.data as T
  const problem = (result.error ?? {}) as {
    type?: string
    title?: string
    detail?: string
    errors?: ApiError['fields']
  }
  throw new ApiError(
    result.response.status,
    problem.type?.split('/').pop() ?? 'error',
    problem.detail ?? problem.title ?? 'Something went wrong.',
    problem.errors ?? [],
  )
}
