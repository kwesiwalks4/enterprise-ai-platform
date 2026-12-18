// Small fetch wrapper: adds the JWT, turns API errors into ApiError, and
// reads server-sent events from the streaming chat endpoint.

const TOKEN_KEY = 'eai_token'
const API = '/api/v1'

// sessionStorage: the token is gone when the tab closes. A production setup
// would use short-lived tokens plus an httpOnly refresh cookie.
export const tokenStore = {
  get: () => sessionStorage.getItem(TOKEN_KEY),
  set: (t: string) => sessionStorage.setItem(TOKEN_KEY, t),
  clear: () => sessionStorage.removeItem(TOKEN_KEY),
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

let onUnauthorized: () => void = () => {}
export function setUnauthorizedHandler(fn: () => void) {
  onUnauthorized = fn
}

async function errorFrom(res: Response): Promise<ApiError> {
  let message = `${res.status} ${res.statusText}`
  try {
    const body = await res.json()
    if (typeof body.detail === 'string') message = body.detail
    else if (Array.isArray(body.detail)) message = body.detail.map((d: { msg: string }) => d.msg).join('; ')
  } catch {
    /* not JSON */
  }
  return new ApiError(res.status, message)
}

function headers(extra?: HeadersInit): Headers {
  const h = new Headers(extra)
  const token = tokenStore.get()
  if (token) h.set('Authorization', `Bearer ${token}`)
  return h
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const isForm = init.body instanceof FormData
  const res = await fetch(API + path, {
    ...init,
    headers: headers(isForm || !init.body ? init.headers : { 'Content-Type': 'application/json', ...init.headers }),
  })
  if (res.status === 401 && tokenStore.get()) onUnauthorized()
  if (!res.ok) throw await errorFrom(res)
  if (res.status === 204) return undefined as T
  return res.json() as Promise<T>
}

export const json = (body: unknown): RequestInit => ({ method: 'POST', body: JSON.stringify(body) })

/** POST JSON and return the response as a file (e.g. the report PDF). */
export async function postForBlob(path: string, body: unknown): Promise<Blob> {
  const res = await fetch(API + path, {
    method: 'POST',
    headers: headers({ 'Content-Type': 'application/json' }),
    body: JSON.stringify(body),
  })
  if (res.status === 401) onUnauthorized()
  if (!res.ok) throw await errorFrom(res)
  return res.blob()
}

export interface SSEHandlers {
  onEvent: (event: string, data: Record<string, unknown>) => void
  signal?: AbortSignal
}

/** POST and read a text/event-stream response. EventSource can't send a body
 * or an Authorization header, so this reads the stream with fetch. */
export async function postStream(path: string, body: unknown, { onEvent, signal }: SSEHandlers) {
  const res = await fetch(API + path, {
    method: 'POST',
    headers: headers({ 'Content-Type': 'application/json' }),
    body: JSON.stringify(body),
    signal,
  })
  if (res.status === 401) onUnauthorized()
  if (!res.ok || !res.body) throw await errorFrom(res)

  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += value
    let sep: number
    while ((sep = buffer.indexOf('\n\n')) !== -1) {
      const block = buffer.slice(0, sep)
      buffer = buffer.slice(sep + 2)
      let event = 'message'
      const data: string[] = []
      for (const line of block.split('\n')) {
        if (line.startsWith('event:')) event = line.slice(6).trim()
        else if (line.startsWith('data:')) data.push(line.slice(5).trimStart())
      }
      if (data.length) onEvent(event, JSON.parse(data.join('\n')))
    }
  }
}
