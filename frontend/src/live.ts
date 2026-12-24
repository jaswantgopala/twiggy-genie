import { call, liveOrders, type Order } from './api'

// One connection serves every order card, because browsers allow only a few at a time.
const watchers = new Set<(order: Order) => void>()
let connection: AbortController | null = null

const tell = (order: Order) => watchers.forEach((watcher) => watcher(order))

async function follow(signal: AbortSignal) {
  while (!signal.aborted) {
    try {
      await liveOrders(signal, tell)
    } catch {
      // Live updates did not work, so ask once instead. If that fails too, we try again below.
      if (!signal.aborted) {
        await call<Order[]>('GET', '/api/orders').then((orders) => orders.forEach(tell), () => {})
      }
    }
    await new Promise((resolve) => setTimeout(resolve, 5000))
  }
}

/** Calls `watcher` whenever one of the user's orders changes. Returns a function that stops it. */
export function watchOrders(watcher: (order: Order) => void): () => void {
  watchers.add(watcher)
  if (!connection) {
    connection = new AbortController()
    follow(connection.signal)
  }
  return () => {
    watchers.delete(watcher)
    if (watchers.size === 0) {
      connection?.abort()
      connection = null
    }
  }
}
