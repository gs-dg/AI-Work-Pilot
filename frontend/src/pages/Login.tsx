import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'

export default function Login() {
  const { login } = useAuth()
  const navigate = useNavigate()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')
    setLoading(true)
    try {
      await login(username, password)
      navigate('/')
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Login failed')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div style={styles.wrapper}>
      {/* Ambient glow orbs */}
      <div style={styles.orbOne} />
      <div style={styles.orbTwo} />

      <div style={styles.card}>
        {/* Logo area */}
        <div style={styles.logoWrap}>
          <div style={styles.logoIcon}>⚡</div>
        </div>
        <h1 style={styles.title}>AI Work Copilot</h1>
        <p style={styles.subtitle}>Your intelligent engineering assistant</p>

        <div style={styles.demoBox}>
          <div style={styles.demoHeader}>
            <span style={styles.demoIcon}>🔑</span>
            <span style={styles.demoLabel}>Demo Credentials</span>
          </div>
          <div style={styles.demoRow}>
            <span style={styles.demoKey}>Username</span>
            <code style={styles.demoValue}>DgUser</code>
          </div>
          <div style={styles.demoRow}>
            <span style={styles.demoKey}>Password</span>
            <code style={styles.demoValue}>user1234</code>
          </div>
        </div>

        {error && (
          <div style={styles.error}>
            <span style={{ marginRight: 6 }}>⚠</span>{error}
          </div>
        )}

        <form onSubmit={handleSubmit} style={styles.form}>
          <div style={styles.fieldGroup}>
            <label style={styles.label} htmlFor="login-user">Username</label>
            <input
              id="login-user"
              style={styles.input}
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              autoComplete="username"
              placeholder="Enter username"
              required
            />
          </div>
          <div style={styles.fieldGroup}>
            <label style={styles.label} htmlFor="login-pass">Password</label>
            <input
              id="login-pass"
              style={styles.input}
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete="current-password"
              placeholder="Enter password"
              required
            />
          </div>
          <button style={{
            ...styles.button,
            opacity: loading ? 0.7 : 1,
            cursor: loading ? 'wait' : 'pointer',
          }} type="submit" disabled={loading}>
            {loading ? (
              <span style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 8 }}>
                <span style={styles.spinner} />
                Signing in…
              </span>
            ) : 'Sign In →'}
          </button>
        </form>
      </div>
    </div>
  )
}

const styles: Record<string, React.CSSProperties> = {
  wrapper: {
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    minHeight: '100vh',
    background: 'linear-gradient(135deg, #0a0a1a 0%, #0d1b2a 40%, #1b2838 100%)',
    position: 'relative',
    overflow: 'hidden',
  },
  orbOne: {
    position: 'absolute',
    width: 400,
    height: 400,
    borderRadius: '50%',
    background: 'radial-gradient(circle, rgba(79,195,247,0.08) 0%, transparent 70%)',
    top: '-10%',
    right: '-5%',
    pointerEvents: 'none',
  },
  orbTwo: {
    position: 'absolute',
    width: 350,
    height: 350,
    borderRadius: '50%',
    background: 'radial-gradient(circle, rgba(129,199,132,0.06) 0%, transparent 70%)',
    bottom: '-8%',
    left: '-3%',
    pointerEvents: 'none',
  },
  card: {
    background: 'rgba(22, 27, 44, 0.85)',
    backdropFilter: 'blur(20px)',
    WebkitBackdropFilter: 'blur(20px)',
    borderRadius: 16,
    border: '1px solid rgba(255,255,255,0.06)',
    padding: '2.5rem 2.25rem',
    width: 380,
    position: 'relative' as const,
    zIndex: 1,
    boxShadow: '0 20px 60px rgba(0,0,0,0.4), 0 0 0 1px rgba(255,255,255,0.03)',
    animation: 'fadeIn 0.5s ease-out',
  },
  logoWrap: {
    display: 'flex',
    justifyContent: 'center',
    marginBottom: 12,
  },
  logoIcon: {
    width: 48,
    height: 48,
    borderRadius: 14,
    background: 'linear-gradient(135deg, #4fc3f7 0%, #29b6f6 50%, #0288d1 100%)',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    fontSize: '1.5rem',
    boxShadow: '0 4px 20px rgba(79,195,247,0.3)',
  },
  title: {
    margin: 0,
    fontSize: '1.5rem',
    fontWeight: 700,
    color: '#fff',
    textAlign: 'center' as const,
    letterSpacing: '-0.02em',
  },
  subtitle: {
    textAlign: 'center' as const,
    color: '#8892a4',
    margin: '0.3rem 0 1.75rem',
    fontSize: '0.88rem',
    fontWeight: 400,
  },
  demoBox: {
    background: 'rgba(79,195,247,0.05)',
    border: '1px solid rgba(79,195,247,0.12)',
    borderRadius: 10,
    padding: '0.85rem 1rem',
    marginBottom: '1.5rem',
  },
  demoHeader: {
    display: 'flex',
    alignItems: 'center',
    gap: 6,
    marginBottom: 8,
  },
  demoIcon: { fontSize: '0.85rem' },
  demoLabel: {
    fontSize: '0.78rem',
    fontWeight: 600,
    color: '#4fc3f7',
    textTransform: 'uppercase' as const,
    letterSpacing: '0.05em',
  },
  demoRow: {
    display: 'flex',
    justifyContent: 'space-between',
    alignItems: 'center',
    padding: '3px 0',
  },
  demoKey: { fontSize: '0.82rem', color: '#8892a4' },
  demoValue: {
    fontSize: '0.82rem',
    color: '#e0e0e0',
    background: 'rgba(255,255,255,0.06)',
    padding: '2px 8px',
    borderRadius: 4,
    fontFamily: "'SF Mono', 'Fira Code', monospace",
  },
  error: {
    background: 'rgba(244,67,54,0.08)',
    border: '1px solid rgba(244,67,54,0.25)',
    borderRadius: 8,
    padding: '0.6rem 0.85rem',
    marginBottom: '1rem',
    fontSize: '0.82rem',
    color: '#ef5350',
    display: 'flex',
    alignItems: 'center',
  },
  form: {
    display: 'flex',
    flexDirection: 'column' as const,
    gap: '1.1rem',
  },
  fieldGroup: {
    display: 'flex',
    flexDirection: 'column' as const,
    gap: 5,
  },
  label: {
    fontSize: '0.8rem',
    fontWeight: 500,
    color: '#8892a4',
    letterSpacing: '0.01em',
  },
  input: {
    padding: '0.65rem 0.85rem',
    borderRadius: 8,
    border: '1px solid rgba(255,255,255,0.08)',
    background: 'rgba(255,255,255,0.04)',
    color: '#fff',
    fontSize: '0.9rem',
    outline: 'none',
    transition: 'border-color 0.2s, box-shadow 0.2s',
  },
  button: {
    marginTop: 6,
    padding: '0.75rem',
    borderRadius: 10,
    border: 'none',
    background: 'linear-gradient(135deg, #4fc3f7 0%, #29b6f6 50%, #0288d1 100%)',
    color: '#fff',
    fontWeight: 700,
    fontSize: '0.92rem',
    letterSpacing: '0.01em',
    boxShadow: '0 4px 16px rgba(79,195,247,0.25)',
  },
  spinner: {
    display: 'inline-block',
    width: 14,
    height: 14,
    border: '2px solid rgba(255,255,255,0.3)',
    borderTopColor: '#fff',
    borderRadius: '50%',
    animation: 'spin 0.6s linear infinite',
  },
}
