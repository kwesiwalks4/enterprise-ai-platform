import { useCallback, useEffect, useRef, useState } from 'react'
import type { FormEvent, KeyboardEvent } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { api, json, postStream } from '../api/client'
import type { ChatMessage, ChatSession, ChatSessionDetail, ChatSessionList, LLMProvider, Source } from '../api/types'
import Answer from '../components/Answer'

const draft = (role: 'user' | 'assistant', content: string, session_id = ''): ChatMessage => ({
  id: `draft-${role}-${Date.now()}`,
  session_id,
  role,
  content,
  sources: null,
  provider: null,
  model: null,
  prompt_tokens: null,
  completion_tokens: null,
  cost_usd: null,
  latency_ms: null,
  created_at: new Date().toISOString(),
})

export default function ChatPage() {
  const { sessionId } = useParams()
  const navigate = useNavigate()
  const [sessions, setSessions] = useState<ChatSession[]>([])
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [providers, setProviders] = useState<LLMProvider[]>([])
  const [provider, setProvider] = useState('')
  const [question, setQuestion] = useState('')
  const [streaming, setStreaming] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const bottom = useRef<HTMLDivElement>(null)
  const abort = useRef<AbortController | null>(null)

  const loadSessions = useCallback(async () => {
    const list = await api<ChatSessionList>('/chat/sessions?page_size=100')
    setSessions(list.items)
  }, [])

  useEffect(() => {
    loadSessions().catch((e) => setError(e.message))
    api<LLMProvider[]>('/chat/providers')
      .then((ps) => {
        const usable = ps.filter((p) => p.configured)
        setProviders(usable)
        setProvider((usable.find((p) => p.is_default) ?? usable[0])?.name ?? '')
      })
      .catch(() => {})
  }, [loadSessions])

  useEffect(() => {
    if (streaming) return // keep the live stream on screen
    if (!sessionId) {
      setMessages([])
      return
    }
    api<ChatSessionDetail>(`/chat/sessions/${sessionId}`)
      .then((s) => setMessages(s.messages))
      .catch(() => navigate('/chat', { replace: true }))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessionId, navigate])

  useEffect(() => {
    // Block body on purpose: newer browsers return a Promise from
    // scrollIntoView, and an effect must not return anything but a cleanup.
    bottom.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  async function send(e?: FormEvent) {
    e?.preventDefault()
    const text = question.trim()
    if (!text || streaming) return
    setError(null)
    setQuestion('')
    setStreaming(true)

    let id = sessionId
    try {
      if (!id) {
        id = (await api<ChatSession>('/chat/sessions', json({}))).id
        navigate(`/chat/${id}`, { replace: true })
      }
      const answer = draft('assistant', '', id)
      setMessages((m) => [...m, draft('user', text, id), answer])
      const update = (patch: Partial<ChatMessage> | ((a: ChatMessage) => Partial<ChatMessage>)) =>
        setMessages((m) => m.map((x) => (x.id === answer.id ? { ...x, ...(typeof patch === 'function' ? patch(x) : patch) } : x)))

      abort.current = new AbortController()
      await postStream(
        `/chat/sessions/${id}/messages/stream`,
        { content: text, provider: provider || undefined },
        {
          signal: abort.current.signal,
          onEvent: (event, data) => {
            if (event === 'sources') update({ sources: data.sources as Source[] })
            else if (event === 'token') update((a) => ({ content: a.content + String(data.text) }))
            else if (event === 'error') setError(String(data.detail))
          },
        },
      )
      // Replace drafts with the stored messages (real ids, model, tokens).
      const stored = await api<ChatSessionDetail>(`/chat/sessions/${id}`)
      setMessages(stored.messages)
    } catch (err) {
      if (!(err instanceof DOMException && err.name === 'AbortError')) {
        setError(err instanceof Error ? err.message : 'Something went wrong')
      }
    } finally {
      setStreaming(false)
      abort.current = null
      loadSessions().catch(() => {})
    }
  }

  async function removeSession(s: ChatSession) {
    if (!confirm(`Delete "${s.title ?? 'New chat'}"?`)) return
    await api(`/chat/sessions/${s.id}`, { method: 'DELETE' })
    if (s.id === sessionId) navigate('/chat')
    loadSessions()
  }

  function onKey(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      send()
    }
  }

  return (
    <div className="chat">
      <aside className="sessions">
        <button className="primary new-chat" onClick={() => navigate('/chat')} disabled={streaming}>
          + New chat
        </button>
        <ul>
          {sessions.map((s) => (
            <li key={s.id} className={s.id === sessionId ? 'on' : ''}>
              <button className="session-title" onClick={() => navigate(`/chat/${s.id}`)} disabled={streaming}>
                {s.title ?? 'New chat'}
              </button>
              <button className="link danger small" title="Delete chat" onClick={() => removeSession(s)}>
                ×
              </button>
            </li>
          ))}
        </ul>
      </aside>

      <section className="conversation">
        <div className="messages">
          {messages.length === 0 && (
            <div className="empty-chat">
              <h2>Ask about your documents</h2>
              <p className="muted">Answers cite the passages they come from. Upload files on the Documents page first.</p>
            </div>
          )}
          {messages.map((m, i) =>
            m.role === 'user' ? (
              <div key={m.id} className="bubble user">
                {m.content}
              </div>
            ) : (
              <Answer key={m.id} message={m} streaming={streaming && i === messages.length - 1} />
            ),
          )}
          <div ref={bottom} />
        </div>

        {error && <p className="error">{error}</p>}
        <form className="composer" onSubmit={send}>
          <textarea
            rows={2}
            placeholder="Ask a question… (Enter to send, Shift+Enter for a new line)"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={onKey}
            maxLength={8000}
          />
          <div className="composer-bar">
            <select value={provider} onChange={(e) => setProvider(e.target.value)} disabled={streaming} title="Language model">
              {providers.map((p) => (
                <option key={p.name} value={p.name}>
                  {p.name} · {p.default_model ?? 'custom'}
                  {p.free ? ' (free)' : ''}
                </option>
              ))}
            </select>
            {streaming ? (
              <button type="button" onClick={() => abort.current?.abort()}>
                Stop
              </button>
            ) : (
              <button className="primary" disabled={!question.trim()}>
                Send
              </button>
            )}
          </div>
        </form>
      </section>
    </div>
  )
}
