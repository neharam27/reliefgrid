import createClient from 'openapi-fetch'
import { refreshSession } from '@/features/auth/session'
import { useAuth } from '@/features/auth/store'
import i18n from '@/lib/i18n'
import { ApiError, problemError, unreachable } from './errors'
import type { paths } from './schema'

export { ApiError }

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
    throw inLanguage(unreachable())
  }
  if (result.response.ok) return result.data as T
  throw inLanguage(problemError(result.response.status, result.error))
}

/** Slugs whose server message says nothing a translation does not. The rest keep the server's
 *  wording, which names the specific thing that was wrong. In English the server's own wording
 *  is kept for all of them. */
const TRANSLATED = new Set([
  'network',
  'unauthorized',
  'forbidden',
  'not-found',
  'rate-limited',
  'payload-too-large',
  'claim-conflict',
  'version-conflict',
  'invalid-transition',
  'location-required',
  'validation-error',
  'organization-exists',
])

function inLanguage(error: ApiError): ApiError {
  if (i18n.language.startsWith('en')) return error
  if (TRANSLATED.has(error.slug)) error.message = i18n.t(`errors.${error.slug}`)
  // An answer that was not one of the API's own, such as a proxy's error page.
  else if (error.slug === 'error') error.message = i18n.t('errors.generic')
  return error
}
