import { setupServer } from 'msw/node'

/** Browser requests are answered here in tests; each test adds the routes it needs. */
export const server = setupServer()
