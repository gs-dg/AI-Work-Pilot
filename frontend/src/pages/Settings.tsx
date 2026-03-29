import { useState, useEffect, useCallback } from 'react'
import { apiFetch } from '../api'

interface MCPCredential {
  service: string
  api_key: string | null
  base_url: string | null
  email: string | null
  authenticated: boolean
}

interface SettingsData {
  user_id: string
  mcp_credentials: MCPCredential[]
  validation_errors: Record<string, string>
}

const SERVICES = ['Git', 'Jira', 'Slack', 'Calendar']
const serviceIcons: Record<string, string> = { Git: '🔀', Jira: '🎫', Slack: '💬', Calendar: '📅' }

const basePlaceholders: Record<string, string> = {
  Git: 'https://api.github.com/repos/owner/repo',
  Jira: 'https://yoursite.atlassian.net',
  Slack: '',
  Calendar: '',
}

const needsBaseUrl = (service: string) => service === 'Git' || service === 'Jira'
const needsEmail = (service: string) => service === 'Jira'

export default function Settings() {
  const [credentials, setCredentials] = useState<MCPCredential[]>(
    SERVICES.map((s) => ({ service: s, api_key: null, base_url: null, email: null, authenticated: false }))
  )
  const [validationErrors, setValidationErrors] = useState<Record<string, string>>({})
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const [visibleKeys, setVisibleKeys] = useState<Set<string>>(new Set())

  const mergeCredentials = (data: SettingsData) => {
    const merged = SERVICES.map((svc) => {
      const existing = data.mcp_credentials.find(
        (c) => c.service.toLowerCase() === svc.toLowerCase()
      )
      return existing || { service: svc, api_key: null, base_url: null, email: null, authenticated: false }
    })
    setCredentials(merged)
    setValidationErrors(data.validation_errors || {})
  }

  const fetchSettings = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const res = await apiFetch('/api/settings')
      if (!res.ok) {
        const data = await res.json().catch(() => ({ detail: 'Failed to load settings' }))
        throw new Error(data.detail || `Error ${res.status}`)
      }
      const data: SettingsData = await res.json()
      if (data.mcp_credentials && data.mcp_credentials.length > 0) {
        mergeCredentials(data)
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to load settings'
      setError(msg)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    fetchSettings()
  }, [fetchSettings])

  const updateCredential = (service: string, field: 'api_key' | 'base_url' | 'email', value: string) => {
    setCredentials((prev) =>
      prev.map((c) => (c.service === service ? { ...c, [field]: value || null } : c))
    )
    setSuccess('')
    // Clear validation error for this service when user edits
    setValidationErrors((prev) => {
      const next = { ...prev }
      delete next[service]
      return next
    })
  }

  const toggleKeyVisibility = (service: string) => {
    setVisibleKeys((prev) => {
      const next = new Set(prev)
      if (next.has(service)) next.delete(service)
      else next.add(service)
      return next
    })
  }

  const handleSave = async () => {
    setSaving(true)
    setError('')
    setSuccess('')
    setValidationErrors({})
    try {
      const res = await apiFetch('/api/settings', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          user_id: 'current',
          mcp_credentials: credentials,
        }),
      })
      if (!res.ok) {
        const data = await res.json().catch(() => ({ detail: 'Failed to save settings' }))
        throw new Error(data.detail || `Error ${res.status}`)
      }
      const data: SettingsData = await res.json()
      if (data.mcp_credentials && data.mcp_credentials.length > 0) {
        mergeCredentials(data)
      }
      const hasErrors = data.validation_errors && Object.keys(data.validation_errors).length > 0
      setSuccess(hasErrors ? 'Settings saved. Some services failed validation.' : 'Settings saved and validated successfully.')
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to save settings'
      setError(msg)
    } finally {
      setSaving(false)
    }
  }

  if (loading) {
    return (
      <div style={styles.loadingWrap}>
        <div style={styles.spinner} />
        <span style={styles.loadingText}>Loading settings…</span>
      </div>
    )
  }

  return (
    <div style={{ animation: 'fadeIn 0.4s ease-out' }}>
      <div style={styles.header}>
        <div>
          <h1 style={styles.title}>Settings</h1>
          <p style={styles.subtitle}>Configure your MCP server connections</p>
        </div>
        <button
          style={{ ...styles.saveBtn, opacity: saving ? 0.6 : 1 }}
          onClick={handleSave}
          disabled={saving}
        >
          {saving ? (
            <span style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <span style={styles.spinnerSmall} />Validating…
            </span>
          ) : '💾 Save & Validate'}
        </button>
      </div>

      {error && <div style={styles.error}><span style={{ marginRight: 6 }}>⚠</span>{error}</div>}
      {success && <div style={styles.success}><span style={{ marginRight: 6 }}>✓</span>{success}</div>}

      <div style={styles.grid}>
        {credentials.map((cred) => {
          const svcError = validationErrors[cred.service]
          const statusColor = cred.authenticated ? '#66bb6a' : svcError ? '#ef5350' : '#4a5568'
          const statusText = cred.authenticated ? 'Connected' : svcError ? 'Failed' : 'Not connected'
          const statusGlow = cred.authenticated
            ? '0 0 6px rgba(102,187,106,0.4)'
            : svcError
              ? '0 0 6px rgba(239,83,80,0.4)'
              : 'none'

          return (
            <div key={cred.service} style={styles.card}>
              <div style={styles.cardHeader}>
                <span style={styles.serviceIcon}>{serviceIcons[cred.service] || '🔌'}</span>
                <h2 style={styles.cardTitle}>{cred.service}</h2>
                <div style={{ flex: 1 }} />
                <div style={styles.statusPill}>
                  <span style={{
                    ...styles.statusDot,
                    background: statusColor,
                    boxShadow: statusGlow,
                  }} />
                  <span style={{
                    color: cred.authenticated ? '#81c784' : svcError ? '#ef5350' : '#5a6577',
                    fontSize: '0.75rem',
                    fontWeight: 500,
                  }}>
                    {statusText}
                  </span>
                </div>
              </div>

              {svcError && (
                <div style={styles.validationError}>
                  <span style={{ marginRight: 4 }}>✕</span>{svcError}
                </div>
              )}

              <div style={styles.fieldGroup}>
                <label style={styles.label}>API Key / Token</label>
                <div style={styles.keyRow}>
                  <input
                    type={visibleKeys.has(cred.service) ? 'text' : 'password'}
                    style={styles.input}
                    value={cred.api_key || ''}
                    onChange={(e) => updateCredential(cred.service, 'api_key', e.target.value)}
                    placeholder="Enter API key or token"
                  />
                  <button
                    style={styles.toggleBtn}
                    onClick={() => toggleKeyVisibility(cred.service)}
                    type="button"
                  >
                    {visibleKeys.has(cred.service) ? '🙈' : '👁️'}
                  </button>
                </div>
              </div>

              {needsEmail(cred.service) && (
                <div style={styles.fieldGroup}>
                  <label style={styles.label}>Email</label>
                  <input
                    type="email"
                    style={styles.input}
                    value={cred.email || ''}
                    onChange={(e) => updateCredential(cred.service, 'email', e.target.value)}
                    placeholder="your-email@company.com"
                  />
                </div>
              )}

              {needsBaseUrl(cred.service) && (
                <div style={styles.fieldGroup}>
                  <label style={styles.label}>Base URL</label>
                  <input
                    type="text"
                    style={styles.input}
                    value={cred.base_url || ''}
                    onChange={(e) => updateCredential(cred.service, 'base_url', e.target.value)}
                    placeholder={basePlaceholders[cred.service] || 'https://...'}
                  />
                </div>
              )}
            </div>
          )
        })}
      </div>
    </div>
  )
}

const styles: Record<string, React.CSSProperties> = {
  loadingWrap: {
    display: 'flex',
    flexDirection: 'column',
    alignItems: 'center',
    justifyContent: 'center',
    minHeight: 300,
    gap: 12,
  },
  spinner: {
    width: 24,
    height: 24,
    border: '2.5px solid rgba(79,195,247,0.15)',
    borderTopColor: '#4fc3f7',
    borderRadius: '50%',
    animation: 'spin 0.7s linear infinite',
  },
  spinnerSmall: {
    display: 'inline-block',
    width: 14,
    height: 14,
    border: '2px solid rgba(255,255,255,0.3)',
    borderTopColor: '#fff',
    borderRadius: '50%',
    animation: 'spin 0.6s linear infinite',
  },
  loadingText: { color: '#8892a4', fontSize: '0.9rem' },
  header: {
    display: 'flex',
    alignItems: 'flex-start',
    justifyContent: 'space-between',
    marginBottom: '1.5rem',
  },
  title: { margin: 0, fontSize: '1.5rem', fontWeight: 700, color: '#fff', letterSpacing: '-0.02em' },
  subtitle: { margin: '0.2rem 0 0', fontSize: '0.85rem', color: '#5a6577' },
  saveBtn: {
    padding: '0.55rem 1.4rem',
    borderRadius: 8,
    border: 'none',
    background: 'linear-gradient(135deg, #4fc3f7 0%, #29b6f6 50%, #0288d1 100%)',
    color: '#fff',
    cursor: 'pointer',
    fontSize: '0.85rem',
    fontWeight: 700,
    boxShadow: '0 2px 12px rgba(79,195,247,0.2)',
  },
  error: {
    background: 'rgba(244,67,54,0.08)',
    border: '1px solid rgba(244,67,54,0.25)',
    borderRadius: 10,
    padding: '0.65rem 1rem',
    marginBottom: '1rem',
    fontSize: '0.85rem',
    color: '#ef5350',
    display: 'flex',
    alignItems: 'center',
  },
  success: {
    background: 'rgba(102,187,106,0.08)',
    border: '1px solid rgba(102,187,106,0.25)',
    borderRadius: 10,
    padding: '0.65rem 1rem',
    marginBottom: '1rem',
    fontSize: '0.85rem',
    color: '#66bb6a',
    display: 'flex',
    alignItems: 'center',
  },
  validationError: {
    background: 'rgba(244,67,54,0.06)',
    border: '1px solid rgba(244,67,54,0.2)',
    borderRadius: 8,
    padding: '0.45rem 0.75rem',
    marginBottom: '0.75rem',
    fontSize: '0.78rem',
    color: '#ef5350',
    display: 'flex',
    alignItems: 'center',
  },
  grid: {
    display: 'grid',
    gridTemplateColumns: 'repeat(2, 1fr)',
    gap: '1.25rem',
  },
  card: {
    background: 'rgba(22, 27, 44, 0.7)',
    backdropFilter: 'blur(12px)',
    border: '1px solid rgba(255,255,255,0.05)',
    borderRadius: 14,
    padding: '1.35rem',
    animation: 'fadeIn 0.4s ease-out',
  },
  cardHeader: {
    display: 'flex',
    alignItems: 'center',
    gap: 8,
    marginBottom: '1.1rem',
  },
  serviceIcon: { fontSize: '1.15rem' },
  cardTitle: { margin: 0, fontSize: '1.05rem', fontWeight: 600, color: '#fff' },
  statusPill: {
    display: 'flex',
    alignItems: 'center',
    gap: 5,
    padding: '3px 10px',
    borderRadius: 12,
    background: 'rgba(255,255,255,0.03)',
  },
  statusDot: {
    width: 7,
    height: 7,
    borderRadius: '50%',
    flexShrink: 0,
  },
  fieldGroup: { marginTop: 12 },
  label: {
    display: 'block',
    fontSize: '0.76rem',
    color: '#5a6577',
    marginBottom: 5,
    fontWeight: 500,
    textTransform: 'uppercase' as const,
    letterSpacing: '0.04em',
  },
  input: {
    width: '100%',
    background: 'rgba(255,255,255,0.03)',
    border: '1px solid rgba(255,255,255,0.08)',
    borderRadius: 8,
    padding: '0.55rem 0.75rem',
    color: '#e0e0e0',
    fontSize: '0.85rem',
    outline: 'none',
    fontFamily: 'inherit',
    boxSizing: 'border-box' as const,
    transition: 'border-color 0.2s, box-shadow 0.2s',
  },
  keyRow: {
    display: 'flex',
    gap: 6,
  },
  toggleBtn: {
    width: 38,
    height: 38,
    borderRadius: 8,
    border: '1px solid rgba(255,255,255,0.08)',
    background: 'rgba(255,255,255,0.03)',
    color: '#4fc3f7',
    cursor: 'pointer',
    fontSize: '0.85rem',
    flexShrink: 0,
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
  },
}
