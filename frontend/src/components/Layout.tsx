import { NavLink, Outlet } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext'

export default function Layout() {
  const { user, logout } = useAuth()
  return (
    <div className="shell">
      <header className="topbar">
        <span className="brand">Enterprise AI</span>
        <nav>
          <NavLink to="/chat">Chat</NavLink>
          <NavLink to="/documents">Documents</NavLink>
          <NavLink to="/agents">Agents</NavLink>
          {(user?.role === 'ADMIN' || user?.role === 'MANAGER') && <NavLink to="/admin">Admin</NavLink>}
        </nav>
        <div className="who">
          <span>{user?.email}</span>
          <span className={`role role-${user?.role.toLowerCase()}`}>{user?.role}</span>
          <button className="link" onClick={logout}>
            Sign out
          </button>
        </div>
      </header>
      <main>
        <Outlet />
      </main>
    </div>
  )
}
