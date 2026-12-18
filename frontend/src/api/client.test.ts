import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError, api, postForBlob, postStream, setUnauthorizedHandler, tokenStore } from './client'

// Minimal sessionStorage for the Node test environment.
const store = new Map<string, string>()
vi.stubGlobal('sessionStorage', {
  getItem: (k: string) => store.get(k) ?? null,
  setItem: (k: string, v: string) => void store.set(k, v),
  removeItem: (k: string) => void store.delete(k),
})

/** A Response whose body arrives in the given pieces, like a real network stream. */
function streamed(pieces: string[], init: ResponseInit = { status: 200 }) {
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const p of pieces) controller.enqueue(new TextEncoder().encode(p))
      controller.close()
    },
  })
  return new Response(body, { ...init, headers: { 'Content-Type': 'text/event-stream' } })
}

beforeEach(() => store.clear())

describe('postStream', () => {
  it('parses events split across network chunks', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        streamed([
          'event: sources\ndata: {"sources":[{"number":1}]}\n\nevent: tok',
          'en\ndata: {"text":"Hel"}\n\nevent: token\ndata: {"text":"lo"}\n',
          '\nevent: done\ndata: {"message_id":"m1"}\n\n',
        ]),
      ),
    )
    const events: [string, unknown][] = []
    await postStream('/x', { a: 1 }, { onEvent: (e, d) => events.push([e, d]) })
    expect(events).toEqual([
      ['sources', { sources: [{ number: 1 }] }],
      ['token', { text: 'Hel' }],
      ['token', { text: 'lo' }],
      ['done', { message_id: 'm1' }],
    ])
  })

  it('sends the bearer token and JSON body', async () => {
    tokenStore.set('abc')
    const fetchMock = vi.fn(async (..._args: unknown[]) => streamed([]))
    vi.stubGlobal('fetch', fetchMock)
    await postStream('/chat', { content: 'hi' }, { onEvent: () => {} })
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit]
    expect(url).toBe('/api/v1/chat')
    expect(new Headers(init.headers).get('Authorization')).toBe('Bearer abc')
    expect(init.body).toBe('{"content":"hi"}')
  })
})

describe('api', () => {
  it('turns FastAPI errors into ApiError with the detail message', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Response.json({ detail: 'Invalid credentials' }, { status: 401 })))
    await expect(api('/auth/login')).rejects.toEqual(new ApiError(401, 'Invalid credentials'))
  })

  it('joins validation errors', async () => {
    const detail = [{ msg: 'too short' }, { msg: 'bad email' }]
    vi.stubGlobal('fetch', vi.fn(async () => Response.json({ detail }, { status: 422 })))
    await expect(api('/auth/register')).rejects.toThrow('too short; bad email')
  })

  it('signs out on 401 when a token is held', async () => {
    tokenStore.set('expired')
    const onUnauthorized = vi.fn()
    setUnauthorizedHandler(onUnauthorized)
    vi.stubGlobal('fetch', vi.fn(async () => Response.json({ detail: 'Invalid token' }, { status: 401 })))
    await expect(api('/users/me')).rejects.toBeInstanceOf(ApiError)
    expect(onUnauthorized).toHaveBeenCalledOnce()
  })

  it('returns undefined for 204', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(null, { status: 204 })))
    await expect(api('/chat/sessions/1', { method: 'DELETE' })).resolves.toBeUndefined()
  })
})

describe('postForBlob', () => {
  it('sends the token and returns the file', async () => {
    tokenStore.set('tok')
    const fetchMock = vi.fn(async () => new Response(new Blob(['%PDF-1.7']), { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)
    const blob = await postForBlob('/agents/report/pdf', { markdown: '# R' })
    expect(await blob.text()).toBe('%PDF-1.7')
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe('/api/v1/agents/report/pdf')
    expect(new Headers(init.headers).get('Authorization')).toBe('Bearer tok')
  })

  it('turns an error response into ApiError', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Response.json({ detail: 'Invalid token' }, { status: 401 })))
    await expect(postForBlob('/x', {})).rejects.toMatchObject({ status: 401, message: 'Invalid token' })
  })
})
