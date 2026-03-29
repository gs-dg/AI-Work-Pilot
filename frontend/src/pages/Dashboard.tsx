import { useState, useEffect, useCallback, useRef } from 'react'
import { apiFetch } from '../api'

interface ActivityEntry {
  source: string
  title: string
  description: string
  timestamp: string
  url?: string
  metadata?: Record<string, unknown>
}

interface ActivitySummary {
  user_id: string
  date: string
  entries: ActivityEntry[]
  warnings: string[]
}

interface StandupReport {
  user_id: string
  date: string
  yesterday: string[]
  today: string[]
  blockers: string[]
}

interface InsightAlert {
  id: string
  type: string
  title: string
  description: string
  affected_items: string[]
  suggested_action: string
  status: string
  created_at: string
}

const sourceIcons: Record<string, string> = {
  git: '🔀', jira: '🎫', slack: '💬', calendar: '📅',
}
const alertIcons: Record<string, string> = {
  risk: '⚠️', opportunity: '💡', blocker: '🚫', deadline: '⏰',
}

export default function Dashboard() {
  const [activity, setActivity] = useState<ActivitySummary | null>(null)
  const [standup, setStandup] = useState<StandupReport | null>(null)
  const [alerts, setAlerts] = useState<InsightAlert[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const fetchAll = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const [actRes, standupRes, alertsRes] = await Promise.allSettled([
        apiFetch('/api/activity/summary', { method: 'POST' }),
        apiFetch('/api/standup/generate', { method: 'POST' }),
        apiFetch('/api/insights/alerts'),
      ])

      if (actRes.status === 'fulfilled' && actRes.value.ok) {
        setActivity(await actRes.value.json())
      }
      if (standupRes.status === 'fulfilled' && standupRes.value.ok) {
        setStandup(await standupRes.value.json())
      }
      if (alertsRes.status === 'fulfilled' && alertsRes.value.ok) {
        setAlerts(await alertsRes.value.json())
      }

      const allFailed =
        (actRes.status === 'rejected' || !actRes.value.ok) &&
        (standupRes.status === 'rejected' || !standupRes.value.ok) &&
        (alertsRes.status === 'rejected' || !alertsRes.value.ok)

      if (allFailed) {
        setError('Failed to load dashboard data. Please try again.')
      }
    } catch {
      setError('An unexpected error occurred.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    fetchAll()
  }, [fetchAll])

  if (loading) {
    return (
      <div style={styles.loadingWrap}>
        <div style={styles.spinner} />
        <span style={styles.loadingText}>Loading dashboard…</span>
      </div>
    )
  }

  return (
    <div style={{ animation: 'fadeIn 0.4s ease-out' }}>
      <div style={styles.header}>
        <div>
          <h1 style={styles.title}>Dashboard</h1>
          <p style={styles.subtitle}>Your daily engineering overview</p>
        </div>
        <button style={styles.refreshBtn} onClick={fetchAll}>
          <span style={{ marginRight: 6 }}>↻</span>Refresh
        </button>
      </div>

      {error && <div style={styles.error}><span style={{ marginRight: 6 }}>⚠</span>{error}</div>}

      <div style={styles.grid}>
        {/* Activity Summary */}
        <div style={styles.card}>
          <div style={styles.cardHeader}>
            <div style={{ ...styles.cardIcon, background: 'linear-gradient(135deg, rgba(79,195,247,0.2), rgba(79,195,247,0.05))' }}>📋</div>
            <h2 style={styles.cardTitle}>Activity Summary</h2>
            {activity && <span style={styles.countBadge}>{activity.entries.length}</span>}
          </div>
          {activity && activity.warnings.length > 0 && (
            <div style={styles.warnings}>
              {activity.warnings.map((w, i) => (
                <div key={i} style={styles.warningItem}>⚠ {w}</div>
              ))}
            </div>
          )}
          {!activity || activity.entries.length === 0 ? (
            <div style={styles.emptyState}>
              <span style={{ fontSize: '1.5rem', marginBottom: 6 }}>📭</span>
              <span>No activity data yet</span>
            </div>
          ) : (
            <div style={styles.entryList}>
              {activity.entries.map((entry, i) => (
                <div key={i} style={styles.entryRow}>
                  <span style={styles.sourceIcon}>{sourceIcons[entry.source.toLowerCase()] || '📌'}</span>
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={styles.entryTop}>
                      <span style={styles.entryTitle}>{entry.title}</span>
                      <span style={styles.sourceBadge}>{entry.source}</span>
                    </div>
                    <div style={styles.entryDesc}>{entry.description}</div>
                    <div style={styles.timestamp}>{new Date(entry.timestamp).toLocaleString()}</div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Standup Report */}
        <StandupCard standup={standup} onUpdate={setStandup} />

        {/* Insight Alerts */}
        <div style={styles.card}>
          <div style={styles.cardHeader}>
            <div style={{ ...styles.cardIcon, background: 'linear-gradient(135deg, rgba(255,167,38,0.2), rgba(255,167,38,0.05))' }}>🔔</div>
            <h2 style={styles.cardTitle}>Insight Alerts</h2>
            {alerts.length > 0 && <span style={{ ...styles.countBadge, background: 'rgba(255,167,38,0.12)', color: '#ffa726' }}>{alerts.length}</span>}
          </div>
          {alerts.length === 0 ? (
            <div style={styles.emptyState}>
              <span style={{ fontSize: '1.5rem', marginBottom: 6 }}>✅</span>
              <span>No alerts — all clear</span>
            </div>
          ) : (
            <div style={styles.entryList}>
              {alerts.map((alert) => (
                <div key={alert.id} style={styles.alertRow}>
                  <span style={styles.alertIcon}>{alertIcons[alert.type.toLowerCase()] || '🔔'}</span>
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={styles.entryTop}>
                      <span style={styles.entryTitle}>{alert.title}</span>
                      <span style={styles.alertTypeBadge}>{alert.type}</span>
                    </div>
                    <div style={styles.entryDesc}>{alert.description}</div>
                    {alert.suggested_action && (
                      <div style={styles.suggestion}>💡 {alert.suggested_action}</div>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

function StandupCard({
  standup,
  onUpdate,
}: {
  standup: StandupReport | null
  onUpdate: (s: StandupReport) => void
}) {
  const [copied, setCopied] = useState(false)

  const hasData =
    standup &&
    (standup.yesterday.length > 0 ||
      standup.today.length > 0 ||
      standup.blockers.length > 0)

  const copyToClipboard = () => {
    if (!standup) return
    const text = [
      standup.yesterday.length > 0
        ? `Yesterday:\n${standup.yesterday.map((i) => `- ${i}`).join('\n')}`
        : '',
      standup.today.length > 0
        ? `Today:\n${standup.today.map((i) => `- ${i}`).join('\n')}`
        : '',
      standup.blockers.length > 0
        ? `Blockers:\n${standup.blockers.map((i) => `- ${i}`).join('\n')}`
        : '',
    ]
      .filter(Boolean)
      .join('\n\n')
    navigator.clipboard.writeText(text).then(() => {
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    })
  }

  const updateSection = (
    section: 'yesterday' | 'today' | 'blockers',
    index: number,
    value: string,
  ) => {
    if (!standup) return
    const updated = [...standup[section]]
    updated[index] = value
    onUpdate({ ...standup, [section]: updated })
  }

  return (
    <div style={styles.card}>
      <div style={styles.cardHeader}>
        <div style={{ ...styles.cardIcon, background: 'linear-gradient(135deg, rgba(129,199,132,0.2), rgba(129,199,132,0.05))' }}>📝</div>
        <h2 style={styles.cardTitle}>Standup Report</h2>
        <div style={{ flex: 1 }} />
        {hasData && (
          <button style={styles.copyBtn} onClick={copyToClipboard}>
            {copied ? '✓ Copied' : '📋 Copy'}
          </button>
        )}
      </div>
      {!hasData ? (
        <div style={styles.emptyState}>
          <span style={{ fontSize: '1.5rem', marginBottom: 6 }}>📝</span>
          <span>No standup data yet</span>
        </div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <EditableSection label="Yesterday" icon="⬅️" items={standup!.yesterday} section="yesterday" onEdit={updateSection} />
          <EditableSection label="Today" icon="➡️" items={standup!.today} section="today" onEdit={updateSection} />
          <EditableSection label="Blockers" icon="🚧" items={standup!.blockers} section="blockers" color="#ef5350" onEdit={updateSection} />
        </div>
      )}
    </div>
  )
}

function EditableSection({
  label,
  icon,
  items,
  section,
  color,
  onEdit,
}: {
  label: string
  icon: string
  items: string[]
  section: 'yesterday' | 'today' | 'blockers'
  color?: string
  onEdit: (section: 'yesterday' | 'today' | 'blockers', index: number, value: string) => void
}) {
  const [editingIndex, setEditingIndex] = useState<number | null>(null)
  const [editValue, setEditValue] = useState('')
  const inputRef = useRef<HTMLInputElement>(null)

  if (items.length === 0) return null

  const startEdit = (index: number) => {
    setEditingIndex(index)
    setEditValue(items[index])
    setTimeout(() => inputRef.current?.focus(), 0)
  }

  const commitEdit = () => {
    if (editingIndex !== null && editValue.trim()) {
      onEdit(section, editingIndex, editValue.trim())
    }
    setEditingIndex(null)
  }

  const accentColor = color || '#4fc3f7'

  return (
    <div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 8 }}>
        <span style={{ fontSize: '0.85rem' }}>{icon}</span>
        <h3 style={{ ...styles.sectionLabel, color: accentColor }}>{label}</h3>
      </div>
      <ul style={styles.bulletList}>
        {items.map((item, i) => (
          <li key={i} style={styles.bulletItem}>
            <span style={{ ...styles.bulletDot, background: accentColor }} />
            {editingIndex === i ? (
              <input
                ref={inputRef}
                style={styles.editInput}
                value={editValue}
                onChange={(e) => setEditValue(e.target.value)}
                onBlur={commitEdit}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') commitEdit()
                  if (e.key === 'Escape') setEditingIndex(null)
                }}
              />
            ) : (
              <span
                onClick={() => startEdit(i)}
                style={{ cursor: 'pointer', flex: 1 }}
                title="Click to edit"
              >
                {item}
              </span>
            )}
          </li>
        ))}
      </ul>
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
  loadingText: { color: '#8892a4', fontSize: '0.9rem' },
  header: {
    display: 'flex',
    alignItems: 'flex-start',
    justifyContent: 'space-between',
    marginBottom: '1.5rem',
  },
  title: {
    margin: 0,
    fontSize: '1.5rem',
    fontWeight: 700,
    color: '#fff',
    letterSpacing: '-0.02em',
  },
  subtitle: {
    margin: '0.2rem 0 0',
    fontSize: '0.85rem',
    color: '#5a6577',
  },
  refreshBtn: {
    padding: '0.5rem 1.1rem',
    borderRadius: 8,
    border: '1px solid rgba(79,195,247,0.25)',
    background: 'rgba(79,195,247,0.06)',
    color: '#4fc3f7',
    cursor: 'pointer',
    fontSize: '0.82rem',
    fontWeight: 600,
    display: 'flex',
    alignItems: 'center',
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
  grid: {
    display: 'grid',
    gridTemplateColumns: '1fr',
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
    gap: 10,
    marginBottom: '1rem',
  },
  cardIcon: {
    width: 32,
    height: 32,
    borderRadius: 9,
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    fontSize: '0.95rem',
    flexShrink: 0,
  },
  cardTitle: {
    margin: 0,
    fontSize: '1rem',
    fontWeight: 600,
    color: '#fff',
  },
  countBadge: {
    background: 'rgba(79,195,247,0.12)',
    color: '#4fc3f7',
    borderRadius: 12,
    padding: '2px 10px',
    fontSize: '0.72rem',
    fontWeight: 700,
    marginLeft: 'auto',
  },
  emptyState: {
    display: 'flex',
    flexDirection: 'column',
    alignItems: 'center',
    justifyContent: 'center',
    padding: '2rem 1rem',
    color: '#5a6577',
    fontSize: '0.88rem',
    gap: 4,
  },
  entryList: {
    display: 'flex',
    flexDirection: 'column',
    gap: 8,
  },
  entryRow: {
    display: 'flex',
    gap: 10,
    alignItems: 'flex-start',
    padding: '0.6rem 0.7rem',
    borderRadius: 8,
    background: 'rgba(255,255,255,0.02)',
    border: '1px solid rgba(255,255,255,0.03)',
    transition: 'background 0.15s',
  },
  sourceIcon: {
    fontSize: '1rem',
    marginTop: 2,
    flexShrink: 0,
  },
  entryTop: {
    display: 'flex',
    alignItems: 'center',
    gap: 8,
    marginBottom: 2,
  },
  entryTitle: {
    fontWeight: 600,
    fontSize: '0.88rem',
    color: '#e0e0e0',
  },
  sourceBadge: {
    background: 'rgba(79,195,247,0.1)',
    color: '#4fc3f7',
    borderRadius: 4,
    padding: '1px 7px',
    fontSize: '0.68rem',
    fontWeight: 600,
    textTransform: 'uppercase' as const,
  },
  entryDesc: {
    fontSize: '0.82rem',
    color: '#8892a4',
    lineHeight: 1.4,
  },
  timestamp: {
    fontSize: '0.72rem',
    color: '#4a5568',
    marginTop: 3,
  },
  alertRow: {
    display: 'flex',
    gap: 10,
    alignItems: 'flex-start',
    padding: '0.6rem 0.7rem',
    borderRadius: 8,
    background: 'rgba(255,167,38,0.03)',
    border: '1px solid rgba(255,167,38,0.08)',
  },
  alertIcon: {
    fontSize: '1rem',
    marginTop: 2,
    flexShrink: 0,
  },
  alertTypeBadge: {
    background: 'rgba(255,167,38,0.1)',
    color: '#ffa726',
    borderRadius: 4,
    padding: '1px 7px',
    fontSize: '0.68rem',
    fontWeight: 600,
    textTransform: 'uppercase' as const,
  },
  suggestion: {
    fontSize: '0.8rem',
    color: '#81c784',
    marginTop: 4,
  },
  warnings: { marginBottom: 10 },
  warningItem: {
    background: 'rgba(255,167,38,0.06)',
    border: '1px solid rgba(255,167,38,0.15)',
    borderRadius: 6,
    padding: '5px 10px',
    fontSize: '0.8rem',
    color: '#ffa726',
    marginBottom: 4,
  },
  sectionLabel: {
    margin: 0,
    fontSize: '0.82rem',
    fontWeight: 600,
    textTransform: 'uppercase' as const,
    letterSpacing: '0.04em',
  },
  bulletList: {
    margin: 0,
    padding: 0,
    listStyle: 'none',
    display: 'flex',
    flexDirection: 'column' as const,
    gap: 6,
  },
  bulletItem: {
    display: 'flex',
    alignItems: 'center',
    gap: 8,
    fontSize: '0.85rem',
    color: '#ccc',
    lineHeight: 1.4,
    padding: '3px 0',
  },
  bulletDot: {
    width: 6,
    height: 6,
    borderRadius: '50%',
    flexShrink: 0,
  },
  copyBtn: {
    padding: '0.35rem 0.85rem',
    borderRadius: 7,
    border: '1px solid rgba(79,195,247,0.2)',
    background: 'rgba(79,195,247,0.06)',
    color: '#4fc3f7',
    cursor: 'pointer',
    fontSize: '0.78rem',
    fontWeight: 600,
  },
  editInput: {
    flex: 1,
    background: 'rgba(255,255,255,0.06)',
    border: '1px solid rgba(79,195,247,0.4)',
    borderRadius: 6,
    padding: '3px 8px',
    color: '#e0e0e0',
    fontSize: '0.85rem',
    outline: 'none',
    fontFamily: 'inherit',
    boxSizing: 'border-box' as const,
  },
}
