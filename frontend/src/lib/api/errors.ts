/** An RFC 7807 problem from the API, or a failure to reach it (status 0).
 *
 *  Kept apart from the client so that the service worker can use it: it has no window. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly slug: string,
    message: string,
    readonly fields: { loc: (string | number)[]; msg: string }[] = [],
    /** Anything else the problem carried, such as who already manages a camp. */
    readonly data: Record<string, unknown> = {},
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

interface Problem {
  type?: string
  title?: string
  detail?: string
  errors?: ApiError['fields']
}

export function problemError(status: number, body: unknown): ApiError {
  const problem = (body ?? {}) as Problem
  return new ApiError(
    status,
    problem.type?.split('/').pop() ?? 'error',
    problem.detail ?? problem.title ?? 'Something went wrong.',
    problem.errors ?? [],
    problem as Record<string, unknown>,
  )
}

export const unreachable = () =>
  new ApiError(0, 'network', 'Could not reach the server. Check your connection.')
