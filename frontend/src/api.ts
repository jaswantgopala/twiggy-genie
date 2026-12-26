// Everything that talks to the backend.
const API = import.meta.env.VITE_API_URL ?? 'http://127.0.0.1:8000'

export type Item = { dish_id: string; name: string; quantity: number; line_total: number }

export type Preview = {
  address: string
  cart: {
    restaurant: { name: string; cuisine: string; rating: number }
    items: Item[]
    total: number
    delivery_minutes: number
    needs_second_confirmation: boolean
    limit_crossed: string | null // such as "your usual budget of ₹500"
  }
}

export type Order = {
  id: string
  status: string
  restaurant_name: string
  items: Item[]
  total: number
  address: string
  minutes_left: number
  can_cancel: boolean
}

export type Profile = {
  diet: string
  allergens: string[]
  city: string
  budget: number | null
  address?: string
}

export type Ideas = {
  meal: string
  dishes: string[]
  usual: { name: string; restaurant_name: string; times: number } | null
}

export type ToolStep = { name: string; ok: boolean; arguments: Record<string, unknown> }

export type ChatEvent =
  | ({ type: 'tool' } & ToolStep)
  | { type: 'words'; text: string } // the reply so far
  | {
      type: 'reply'
      text: string
      needs_yes: boolean
      preview: Preview | null
      order: Order | null
    }
  | { type: 'done'; seconds: number; model_calls: number }
  | { type: 'error'; text: string }

export class SignedOut extends Error {}

export const getToken = () => localStorage.getItem('token')
export const isSignedIn = () => getToken() !== null
export const saveToken = (token: string) => localStorage.setItem('token', token)
export const signOut = () => localStorage.removeItem('token')

function explain(status: number, body: { detail?: unknown; message?: string }): string {
  if (body.message) return body.message
  if (typeof body.detail === 'string') return body.detail
  if (Array.isArray(body.detail)) {
    return body.detail.map((d) => `${d.loc?.at(-1)}: ${d.msg}`).join('. ')
  }
  return `Something went wrong (${status}).`
}

async function send(
  method: string,
  path: string,
  body?: unknown,
  signal?: AbortSignal,
  token = getToken(),
): Promise<Response> {
  let reply: Response
  try {
    reply = await fetch(API + path, {
      method,
      headers: {
        ...(body ? { 'Content-Type': 'application/json' } : {}),
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: body ? JSON.stringify(body) : undefined,
      signal,
    })
  } catch {
    throw new Error('Cannot reach the server. It may be waking up, so try again in a minute.')
  }
  if (reply.status === 401 && token) throw new SignedOut('Please sign in again.')
  if (!reply.ok) throw new Error(explain(reply.status, await reply.json().catch(() => ({}))))
  return reply
}

/** Starts the free server, which sleeps when nobody uses it. Resolves when it is ready. */
export const wakeServer = () => fetch(`${API}/health`)

export async function call<T>(
  method: string,
  path: string,
  body?: unknown,
  token = getToken(),
): Promise<T> {
  const reply = await send(method, path, body, undefined, token)
  return reply.status === 204 ? (undefined as T) : reply.json()
}

/**
 * Reports each order now and every time it changes, until nothing is on its way (server-sent events).
 * We read them with fetch, because EventSource would need the token in the web address.
 */
export async function liveOrders(signal: AbortSignal, onOrder: (order: Order) => void) {
  const stop = new AbortController()
  const abort = () => stop.abort()
  signal.addEventListener('abort', abort)
  // The server writes every 2 seconds, so 15 quiet seconds mean the connection is lost.
  let quiet = setTimeout(abort, 15000)
  try {
    const reply = await send('GET', '/api/orders/live', undefined, stop.signal)
    const reader = reply.body!.pipeThrough(new TextDecoderStream()).getReader()
    let waiting = ''
    for (;;) {
      const { done, value } = await reader.read()
      if (done) break
      clearTimeout(quiet)
      quiet = setTimeout(abort, 15000)
      const events = (waiting + value).split('\n\n')
      waiting = events.pop()! // the last event may be incomplete
      for (const event of events) if (event.startsWith('data: ')) onOrder(JSON.parse(event.slice(6)))
    }
  } finally {
    clearTimeout(quiet)
    signal.removeEventListener('abort', abort)
  }
}

/** Sends a message and reports each event as soon as it arrives. */
export async function chat(
  message: string,
  review: boolean,
  onEvent: (event: ChatEvent) => void,
) {
  const reply = await send('POST', '/api/chat', { message, review })
  const reader = reply.body!.pipeThrough(new TextDecoderStream()).getReader()
  let waiting = ''
  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    const lines = (waiting + value).split('\n')
    waiting = lines.pop()! // the last line may be incomplete
    for (const line of lines) if (line) onEvent(JSON.parse(line))
  }
}