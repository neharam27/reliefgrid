import createClient from 'openapi-fetch'
import { refreshSession } from '@/features/auth/session'
import { useAuth } from '@/features/auth/store'
import { problemError, unreachable } from './errors'
import type { paths } from './schema'

export { ApiError } from './errors'

/** Sends the access token and, if it has expired, refreshes it and tries once more. */
async function authorisedFetch(request: Request): Promise<Response> {
  const token = useAuth.getState().accessToken
  const again = request.clone() // the body can only be read once
  if (token) request.headers.set('Authorization', `Bearer ${token}`)
  const response = await fetch(request)
  // No token yet is normal for a volunteer who opened the app without a connection.
  if (response.status !== 401 || useAuth.getState().status !== 'signedIn') return response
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
    throw unreachable()
  }
  if (result.response.ok) return result.data as T
  throw problemError(result.response.status, result.error)
}
