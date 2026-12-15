/** One live connection to the API, reconnecting until told to stop. */

export interface LiveEvent {
  id?: string
  type: string
  ts?: string
  trace_id?: string | null
  data?: unknown
}

export type ConnectionState = 'live' | 'connecting' | 'offline'

export interface LiveOptions {
  /** Where to connect, or null when nobody is signed in. */
  url: () => string | null
  onEvent: (event: LiveEvent) => void
  onState: (state: ConnectionState) => void
  /** Connected (again): anything may have changed meanwhile. */
  onConnected: () => void
  /** The server rejected the token. Resolves false if there is no getting a new one. */
  refresh: () => Promise<boolean>
  createSocket?: (url: string) => WebSocket
  random?: () => number
}

const UNAUTHORIZED = 4401
/** The server pings every 20 s, so this much silence means the line is dead. */
const SILENCE_MS = 45_000

/** 0.5 s doubling to 30 s, with jitter so that a restarted server is not stampeded. */
export function backoffDelay(attempt: number, random: () => number = Math.random): number {
  return Math.min(30_000, 500 * 2 ** attempt) * (0.5 + random() / 2)
}

export class LiveSocket {
  private socket: WebSocket | null = null
  private retry: ReturnType<typeof setTimeout> | undefined
  private watchdog: ReturnType<typeof setTimeout> | undefined
  private attempt = 0
  private stopped = true

  constructor(private readonly options: LiveOptions) {}

  start(): void {
    if (!this.stopped) return
    this.stopped = false
    window.addEventListener('online', this.reconnectNow)
    this.connect()
  }

  stop(): void {
    this.stopped = true
    window.removeEventListener('online', this.reconnectNow)
    clearTimeout(this.retry)
    this.discard()
    this.options.onState('offline')
  }

  private reconnectNow = () => {
    if (this.stopped) return
    clearTimeout(this.retry)
    this.attempt = 0
    this.discard()
    this.connect()
  }

  private connect(): void {
    const url = this.options.url()
    if (!url) return
    this.options.onState('connecting')
    const socket = (this.options.createSocket ?? ((u) => new WebSocket(u)))(url)
    this.socket = socket
    socket.onmessage = (message) => this.receive(String(message.data))
    socket.onclose = (close) => void this.closed(close.code)
  }

  private receive(raw: string): void {
    this.watch()
    let event: LiveEvent
    try {
      event = JSON.parse(raw) as LiveEvent
    } catch {
      return
    }
    if (event.type === 'hello') {
      this.attempt = 0
      this.options.onState('live')
      this.options.onConnected()
    } else if (event.type !== 'ping') {
      this.options.onEvent(event)
    }
  }

  private watch(): void {
    clearTimeout(this.watchdog)
    this.watchdog = setTimeout(this.reconnectNow, SILENCE_MS)
  }

  private discard(): void {
    clearTimeout(this.watchdog)
    const socket = this.socket
    this.socket = null
    if (socket) {
      socket.onmessage = null
      socket.onclose = null
      socket.close()
    }
  }

  private async closed(code: number): Promise<void> {
    this.discard()
    if (this.stopped) return
    this.options.onState(navigator.onLine ? 'connecting' : 'offline')
    if (code === UNAUTHORIZED && !(await this.options.refresh())) {
      if (navigator.onLine) this.options.onState('offline')
    }
    if (this.stopped) return
    clearTimeout(this.retry)
    this.retry = setTimeout(() => this.connect(), backoffDelay(this.attempt++, this.options.random))
  }
}
