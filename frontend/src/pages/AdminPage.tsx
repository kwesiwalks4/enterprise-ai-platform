import { useCallback, useEffect, useState } from 'react'
import { ApiError, api } from '../api/client'
import type { AuditPage, Role, Usage, User } from '../api/types'
import { useAuth } from '../auth/AuthContext'

const ROLES: Role[] = ['EMPLOYEE', 'MANAGER', 'ADMIN']

function Stat({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="stat">
      <span className="muted">{label}</span>
      <strong>{value}</strong>
    </div>
  )
}

export default function AdminPage() {
  const { user } = useAuth()
  const isAdmin = user?.role === 'ADMIN'
  const [days, setDays] = useState(30)
  const [usage, setUsage] = useState<Usage | null>(null)
  const [audit, setAudit] = useState<AuditPage | null>(null)
  const [action, setAction] = useState('')
  const [users, setUsers] = useState<User[]>([])
  const [error, setError] = useState<string | null>(null)

  const loadUsage = useCallback(() => api<Usage>(`/admin/usage?days=${days}`).then(setUsage), [days])
  const loadAudit = useCallback(
    () => api<AuditPage>(`/admin/audit-logs?page_size=50${action ? `&action=${encodeURIComponent(action)}` : ''}`).then(setAudit),
    [action],
  )
  const loadUsers = useCallback(() => api<User[]>('/admin/users').then(setUsers), [])

  useEffect(() => {
    loadUsage().catch((e) => setError(e.message))
  }, [loadUsage])
  useEffect(() => {
    if (isAdmin) loadAudit().catch((e) => setError(e.message))
  }, [isAdmin, loadAudit])
  useEffect(() => {
    if (isAdmin) loadUsers().catch((e) => setError(e.message))
  }, [isAdmin, loadUsers])

  async function changeRole(target: User, role: Role) {
    try {
      await api(`/users/${target.id}/role`, { method: 'PATCH', body: JSON.stringify({ role }) })
      await Promise.all([loadUsers(), loadAudit()])
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Could not change the role')
    }
  }

  return (
    <div className="page">
      <h2>Admin</h2>
      {error && <p className="error">{error}</p>}

      <section>
        <div className="section-head">
          <h3>Usage and cost</h3>
          <select value={days} onChange={(e) => setDays(Number(e.target.value))}>
            <option value={1}>Last 24 hours</option>
            <option value={7}>Last 7 days</option>
            <option value={30}>Last 30 days</option>
          </select>
        </div>
        {usage && (
          <>
            <div className="stat-grid">
              <Stat label="Answers and agent runs" value={usage.answers} />
              <Stat label="Active users" value={usage.active_users} />
              <Stat label="Tokens" value={(usage.prompt_tokens + usage.completion_tokens).toLocaleString()} />
              <Stat label="Estimated cost" value={`$${usage.cost_usd.toFixed(4)}`} />
            </div>
            <table className="doc-table">
              <thead>
                <tr>
                  <th>Source</th>
                  <th>Provider</th>
                  <th>Model</th>
                  <th>Runs</th>
                  <th>LLM calls</th>
                  <th>Prompt tokens</th>
                  <th>Completion tokens</th>
                  <th>Cost</th>
                  <th>Avg latency</th>
                </tr>
              </thead>
              <tbody>
                {usage.by_model.map((r) => (
                  <tr key={`${r.source}/${r.provider}/${r.model}`}>
                    <td>{r.source}</td>
                    <td>{r.provider ?? '–'}</td>
                    <td>{r.model ?? '–'}</td>
                    <td>{r.answers}</td>
                    <td>{r.llm_calls}</td>
                    <td>{r.prompt_tokens.toLocaleString()}</td>
                    <td>{r.completion_tokens.toLocaleString()}</td>
                    <td>${r.cost_usd.toFixed(4)}</td>
                    <td>{r.avg_latency_ms !== null ? `${(r.avg_latency_ms / 1000).toFixed(1)} s` : '–'}</td>
                  </tr>
                ))}
                {usage.by_model.length === 0 && (
                  <tr>
                    <td colSpan={9} className="muted">
                      No answers in this period.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </>
        )}
      </section>

      {isAdmin && (
        <section>
          <h3>Users</h3>
          <table className="doc-table">
            <thead>
              <tr>
                <th>Email</th>
                <th>Role</th>
                <th>Joined</th>
              </tr>
            </thead>
            <tbody>
              {users.map((u) => (
                <tr key={u.id}>
                  <td>{u.email}</td>
                  <td>
                    <select
                      aria-label={`Role for ${u.email}`}
                      value={u.role}
                      disabled={u.id === user?.id}
                      onChange={(e) => changeRole(u, e.target.value as Role)}
                    >
                      {ROLES.map((r) => (
                        <option key={r}>{r}</option>
                      ))}
                    </select>
                  </td>
                  <td>{new Date(u.created_at).toLocaleDateString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="muted">A new role applies from that user's next sign-in.</p>
        </section>
      )}

      {isAdmin && audit && (
        <section>
          <div className="section-head">
            <h3>Audit log ({audit.total})</h3>
            <select value={action} onChange={(e) => setAction(e.target.value)}>
              <option value="">All actions</option>
              <option value="USER_">Sign-ups and logins</option>
              <option value="DOCUMENT">Documents</option>
              <option value="RAG_QUERY">Questions</option>
              <option value="CHAT_">Chats</option>
              <option value="ROLE_CHANGED">Role changes</option>
            </select>
          </div>
          <table className="doc-table">
            <thead>
              <tr>
                <th>When</th>
                <th>Who</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {audit.items.map((a) => (
                <tr key={a.id}>
                  <td>{new Date(a.timestamp).toLocaleString()}</td>
                  <td>{a.user_email ?? '–'}</td>
                  <td className="mono">{a.action}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
    </div>
  )
}
