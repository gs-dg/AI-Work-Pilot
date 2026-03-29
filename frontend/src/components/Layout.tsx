import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'

const navItems = [
  { to: '/', label: 'Dashboard', icon: '📊' },
  { to: '/meetings', label: 'Meetings', icon: '🎙️' },
  { to: '/chat', label: 'Chat', icon: '💬' },
  { to: '/settings', label: 'Settings', icon: '⚙️' },
]

export default function Layout() {
  const { user, logout } = useAuth()
  const navigate = useNavigate()

  const handleLogout = () => {
    logout()
    navigate('/login')
  }

  return (
    <div style={{ display: 'flex', height: '100vh', width: '100vw', background: '#0a0a1a', overflow: 'hidden' }}>
      <nav style={styles.sidebar}>
        {/* Brand */}
        <div style={styles.brand}>
          <div style={styles.brandIcon}>⚡</div>
          <div>
            <div style={styles.brandName}>AI Copilot</div>
            <div style={styles.brandSub}>Work Assistant</div>
          </div>
        </div>

        {/* Nav links */}
        <div style={styles.navSection}>
          <div style={styles.navLabel}>NAVIGATION</div>
          {navItems.map(({ to, label, icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === '/'}
              style={({ isActive }) => ({
                ...styles.navLink,
                color: isActive ? '#fff' : '#8892a4',
                background: isActive
                  ? 'linear-gradient(135deg, rgba(79,195,247,0.15) 0%, rgba(79,195,247,0.05) 100%)'
                  : 'transparent',
                borderLeft: isActive ? '3px solid #4fc3f7' : '3px solid transparent',
              })}
            >
              <span style={{ fontSize: '1rem', width: 24, textAlign: 'center' as const }}>{icon}</span>
              <span>{label}</span>
            </NavLink>
          ))}
        </div>

        {/* User section */}
        <div style={styles.userSection}>
          <div style={styles.userInfo}>
            <div style={styles.avatar}>
              {user ? user.charAt(0).toUpperCase() : '?'}
            </div>
            <div>
              <div style={styles.userName}>{user || 'Guest'}</div>
              <div style={styles.userRole}>Developer</div>
            </div>
          </div>
          <button onClick={handleLogout} style={styles.logoutBtn}>
            Sign Out
          </button>
        </div>
      </nav>

      <main style={styles.main}>
        <Outlet />
      </main>
    </div>
  )
}

const styles: Record<string, React.CSSProperties> = {
  sidebar: {
    width: 240,
    height: '100vh',
    position: 'fixed' as const,
    top: 0,
    left: 0,
    background: 'linear-gradient(180deg, #111827 0%, #0f172a 100%)',
    borderRight: '1px solid rgba(255,255,255,0.04)',
    padding: '1.25rem 0',
    display: 'flex',
    flexDirection: 'column',
    flexShrink: 0,
    overflow: 'hidden',
    zIndex: 10,
  },
  brand: {
    display: 'flex',
    alignItems: 'center',
    gap: 10,
    padding: '0 1.25rem',
    marginBottom: '1.75rem',
  },
  brandIcon: {
    width: 36,
    height: 36,
    borderRadius: 10,
    background: 'linear-gradient(135deg, #4fc3f7 0%, #0288d1 100%)',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    fontSize: '1.1rem',
    boxShadow: '0 2px 12px rgba(79,195,247,0.25)',
    flexShrink: 0,
  },
  brandName: {
    fontSize: '0.95rem',
    fontWeight: 700,
    color: '#fff',
    letterSpacing: '-0.01em',
    lineHeight: 1.2,
  },
  brandSub: {
    fontSize: '0.68rem',
    color: '#5a6577',
    fontWeight: 500,
  },
  navSection: {
    flex: 1,
    display: 'flex',
    flexDirection: 'column',
    gap: 2,
    padding: '0 0.75rem',
  },
  navLabel: {
    fontSize: '0.65rem',
    fontWeight: 600,
    color: '#4a5568',
    letterSpacing: '0.08em',
    padding: '0 0.5rem',
    marginBottom: 6,
  },
  navLink: {
    display: 'flex',
    alignItems: 'center',
    gap: 10,
    textDecoration: 'none',
    padding: '0.55rem 0.6rem',
    borderRadius: 8,
    fontSize: '0.85rem',
    fontWeight: 500,
    transition: 'all 0.15s ease',
  },
  userSection: {
    borderTop: '1px solid rgba(255,255,255,0.05)',
    padding: '0.85rem 1.25rem 0',
    marginTop: 'auto',
  },
  userInfo: {
    display: 'flex',
    alignItems: 'center',
    gap: 10,
    marginBottom: 10,
  },
  avatar: {
    width: 32,
    height: 32,
    borderRadius: 8,
    background: 'linear-gradient(135deg, #4fc3f7 0%, #0288d1 100%)',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    fontSize: '0.8rem',
    fontWeight: 700,
    color: '#fff',
    flexShrink: 0,
  },
  userName: {
    fontSize: '0.82rem',
    fontWeight: 600,
    color: '#e0e0e0',
    lineHeight: 1.2,
  },
  userRole: {
    fontSize: '0.68rem',
    color: '#5a6577',
  },
  logoutBtn: {
    width: '100%',
    padding: '0.45rem 0.75rem',
    borderRadius: 7,
    border: '1px solid rgba(255,255,255,0.06)',
    background: 'rgba(255,255,255,0.03)',
    color: '#8892a4',
    cursor: 'pointer',
    fontSize: '0.78rem',
    fontWeight: 500,
    textAlign: 'left' as const,
  },
  main: {
    flex: 1,
    marginLeft: 240,
    padding: '1.75rem 2rem',
    overflowY: 'auto' as const,
    background: '#0a0a1a',
    height: '100vh',
  },
}
