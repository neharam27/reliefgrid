import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { backoffDelay, LiveSocket, type ConnectionState } from '@/lib/ws'

class FakeSocket {
  static all: FakeSocket[] = []
  onmessage: ((message: { data: string }) => void) | null = null
  onclose: ((close: { code: number }) => void) | null = null
  closed = false
  constructor(readonly url: string) {
    FakeSocket.all.push(this)
  }
  close() {
    this.closed = true
  }
  send(message: unknown) {
    this.onmessage?.({ data: JSON.stringify(message) })
  }
  drop(code = 1006) {
    this.onclose?.({ code })
  }
}

function setup(refresh = () => Promise.resolve(true)) {
  const states: ConnectionState[] = []
  const events: string[] = []
  const connected = vi.fn()
  const live = new LiveSocket({
    url: () => 'ws://test/api/v1/ws?token=t',
    onEvent: (e) => events.push(e.type),
    onState: (s) => states.push(s),
    onConnected: connected,
    refresh,
    createSocket: (url) => new FakeSocket(url) as unknown as WebSocket,
    random: () => 0.5,
  })
  return { live, states, events, connected }
}

beforeEach(() => {
  vi.useFakeTimers()
  FakeSocket.all = []
})
afterEach(() => vi.useRealTimers())

describe('backoffDelay', () => {
  it('doubles from half a second up to 30 seconds, with jitter', () => {
    expect([0, 1, 2, 3].map((n) => backoffDelay(n, () => 1))).toEqual([500, 1000, 2000, 4000])
    expect(backoffDelay(20, () => 1)).toBe(30_000)
    expect(backoffDelay(3, () => 0)).toBe(2000)
  })
})

describe('LiveSocket', () => {
  it('is live once the server says hello, and reports each event', () => {
    const { live, states, events, connected } = setup()
    live.start()
    const socket = FakeSocket.all[0]!
    expect(states).toEqual(['connecting'])
    socket.send({ type: 'hello' })
    socket.send({ type: 'ping' })
    socket.send({ type: 'request.created', data: {} })
    expect(states.at(-1)).toBe('live')
    expect(connected).toHaveBeenCalledTimes(1)
    expect(events).toEqual(['request.created'])
    live.stop()
  })

  it('reconnects after a drop and tells the app to refetch', async () => {
    const { live, states, connected } = setup()
    live.start()
    FakeSocket.all[0]!.send({ type: 'hello' })
    FakeSocket.all[0]!.drop()
    await vi.advanceTimersByTimeAsync(0)
    expect(states.at(-1)).toBe('connecting')
    await vi.advanceTimersByTimeAsync(1000)
    expect(FakeSocket.all).toHaveLength(2)
    FakeSocket.all[1]!.send({ type: 'hello' })
    expect(connected).toHaveBeenCalledTimes(2)
    live.stop()
  })

  it('gets a new token when the server refuses the old one', async () => {
    const refresh = vi.fn(() => Promise.resolve(true))
    const { live } = setup(refresh)
    live.start()
    FakeSocket.all[0]!.drop(4401)
    await vi.advanceTimersByTimeAsync(1000)
    expect(refresh).toHaveBeenCalledTimes(1)
    expect(FakeSocket.all).toHaveLength(2)
    live.stop()
  })

  it('treats long silence as a dead line', async () => {
    const { live } = setup()
    live.start()
    FakeSocket.all[0]!.send({ type: 'hello' })
    await vi.advanceTimersByTimeAsync(46_000)
    expect(FakeSocket.all[0]?.closed).toBe(true)
    expect(FakeSocket.all).toHaveLength(2)
    live.stop()
  })

  it('stays down once stopped', async () => {
    const { live, states } = setup()
    live.start()
    live.stop()
    await vi.advanceTimersByTimeAsync(60_000)
    expect(FakeSocket.all).toHaveLength(1)
    expect(states.at(-1)).toBe('offline')
  })
})
