import { useState, useRef, useEffect, useCallback } from 'react'
import { apiFetch } from '../api'

interface Source {
  id: string
  content: string
  source_type: string
  timestamp: string
  related_users: string[]
  related_tickets: string[]
  similarity_score: number
}

interface Message {
  role: 'user' | 'assistant'
  text: string
  sources?: Source[]
}

export default function Chat() {
  const [messages, setMessages] = useState<Message[]>([])
  const [input, setInput] = useState('')
  const [sessionId, setSessionId] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [expandedSources, setExpandedSources] = useState<Set<number>>(new Set())
  const bottomRef = useRef<HTMLDivElement>(null)
  const textareaRef = useRef<HTMLTextAreaElement>(null)

  const scrollToBottom = useCallback(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [])

  useEffect(() => {
    scrollToBottom()
  }, [messages, loading, scrollToBottom])

  const handleNewChat = () => {
    setMessages([])
    setSessionId(null)
    setError('')
    setExpandedSources(new Set())
    setInput('')
  }

  const toggleSources = (index: number) => {
    setExpandedSources((prev) => {
      const next = new Set(prev)
      if (next.has(index)) next.delete(index)
      else next.add(index)
      return next
    })
  }

  const sendMessage = async () => {
    const question = input.trim()
    if (!question || loading) return
    if (question.length > 2000) {
      setError('Message must be 2000 characters or fewer.')
      return
    }

    setInput('')
    setError('')
    setMessages((prev) => [...prev, { role: 'user', text: question }])
    setLoading(true)

    try {
      const body: Record<string, string> = { question }
      if (sessionId) body.session_id = sessionId

      const res = await apiFetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      })

      if (!res.ok) {
        const data = await res.json().catch(() => ({ detail: 'Request failed' }))
        throw new Error(data.detail || `Error ${res.status}`)
      }

      const data = await res.json()
      setSessionId(data.session_id)
      setMessages((prev) => [
        ...prev,
        { role: 'assistant', text: data.answer, sources: data.sources },
      ])
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Something went wrong'
      setError(msg)
    } finally {
      setLoading(false)
    }
  }

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      sendMessage()
    }
  }

  return (
    <div style={styles.container}>
      <div style={styles.header}>
        <div>
          <h1 style={styles.title}>Chat</h1>
          <p style={styles.subtitle}>Ask about your work context</p>
        </div>
        <button style={styles.newChatBtn} onClick={handleNewChat}>
          <span style={{ marginRight: 6 }}>✨</span>New Chat
        </button>
      </div>

      <div className="hide-scrollbar" style={styles.messagesArea}>
        {messages.length === 0 && !loading && (
          <div style={styles.emptyState}>
            <div style={styles.emptyIcon}>💬</div>
            <div style={styles.emptyTitle}>Start a conversation</div>
            <div style={styles.emptyHint}>Ask about meetings, commits, tickets, PRs…</div>
          </div>
        )}

        {messages.map((msg, i) => (
          <div
            key={i}
            style={{
              ...styles.messageBubbleRow,
              justifyContent: msg.role === 'user' ? 'flex-end' : 'flex-start',
              animation: 'fadeIn 0.3s ease-out',
            }}
          >
            {msg.role === 'assistant' && <div style={styles.avatarBot}>⚡</div>}
            <div
              style={{
                ...styles.bubble,
                ...(msg.role === 'user' ? styles.userBubble : styles.assistantBubble),
              }}
            >
              <div style={styles.messageText}>{msg.text}</div>
              {msg.role === 'assistant' && msg.sources && msg.sources.length > 0 && (
                <div style={styles.sourcesSection}>
                  <button style={styles.sourcesToggle} onClick={() => toggleSources(i)}>
                    {expandedSources.has(i) ? '▾' : '▸'} {msg.sources.length} source{msg.sources.length !== 1 ? 's' : ''}
                  </button>
                  {expandedSources.has(i) && (
                    <div style={styles.sourcesList}>
                      {msg.sources.map((src, si) => (
                        <div key={si} style={styles.sourceCard}>
                          <div style={styles.sourceHeader}>
                            <span style={styles.sourceBadge}>{src.source_type}</span>
                            <span style={styles.sourceScore}>{(src.similarity_score * 100).toFixed(0)}%</span>
                          </div>
                          <div style={styles.sourceContent}>{src.content}</div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
            {msg.role === 'user' && <div style={styles.avatarUser}>You</div>}
          </div>
        ))}

        {loading && (
          <div style={{ ...styles.messageBubbleRow, justifyContent: 'flex-start', animation: 'fadeIn 0.3s ease-out' }}>
            <div style={styles.avatarBot}>⚡</div>
            <div style={{ ...styles.bubble, ...styles.assistantBubble }}>
              <div style={styles.loadingDots}>
                <span style={styles.dot}>●</span>
                <span style={{ ...styles.dot, animationDelay: '0.2s' }}>●</span>
                <span style={{ ...styles.dot, animationDelay: '0.4s' }}>●</span>
              </div>
            </div>
          </div>
        )}

        <div ref={bottomRef} />
      </div>

      {error && <div style={styles.error}><span style={{ marginRight: 6 }}>⚠</span>{error}</div>}

      <div style={styles.inputArea}>
        <textarea
          ref={textareaRef}
          style={styles.textarea}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="Ask about your work context…"
          rows={1}
          disabled={loading}
        />
        <button
          style={{ ...styles.sendBtn, opacity: !input.trim() || loading ? 0.4 : 1 }}
          onClick={sendMessage}
          disabled={!input.trim() || loading}
        >
          ↑
        </button>
      </div>
    </div>
  )
}

const styles: Record<string, React.CSSProperties> = {
  container: {
    display: 'flex',
    flexDirection: 'column',
    height: 'calc(100vh - 3.5rem)',
    maxHeight: 'calc(100vh - 3.5rem)',
    animation: 'fadeIn 0.4s ease-out',
  },
  header: {
    display: 'flex',
    alignItems: 'flex-start',
    justifyContent: 'space-between',
    marginBottom: '0.75rem',
    flexShrink: 0,
  },
  title: { margin: 0, fontSize: '1.5rem', fontWeight: 700, color: '#fff', letterSpacing: '-0.02em' },
  subtitle: { margin: '0.15rem 0 0', fontSize: '0.85rem', color: '#5a6577' },
  newChatBtn: {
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
  messagesArea: {
    flex: 1,
    overflowY: 'auto',
    display: 'flex',
    flexDirection: 'column',
    gap: 12,
    paddingBottom: 8,
  },
  emptyState: {
    display: 'flex',
    flexDirection: 'column',
    alignItems: 'center',
    justifyContent: 'center',
    flex: 1,
    gap: 6,
    padding: '2rem',
  },
  emptyIcon: { fontSize: '2.5rem', marginBottom: 4 },
  emptyTitle: { fontSize: '1.05rem', fontWeight: 600, color: '#e0e0e0' },
  emptyHint: { fontSize: '0.85rem', color: '#5a6577' },
  messageBubbleRow: {
    display: 'flex',
    gap: 8,
    alignItems: 'flex-end',
  },
  avatarBot: {
    width: 28,
    height: 28,
    borderRadius: 8,
    background: 'linear-gradient(135deg, #4fc3f7 0%, #0288d1 100%)',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    fontSize: '0.75rem',
    flexShrink: 0,
    boxShadow: '0 2px 8px rgba(79,195,247,0.2)',
  },
  avatarUser: {
    width: 28,
    height: 28,
    borderRadius: 8,
    background: 'rgba(79,195,247,0.15)',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    fontSize: '0.6rem',
    fontWeight: 700,
    color: '#4fc3f7',
    flexShrink: 0,
  },
  bubble: {
    maxWidth: '72%',
    borderRadius: 14,
    padding: '0.7rem 0.95rem',
    fontSize: '0.9rem',
    lineHeight: 1.5,
    wordBreak: 'break-word',
  },
  userBubble: {
    background: 'linear-gradient(135deg, rgba(79,195,247,0.18) 0%, rgba(79,195,247,0.08) 100%)',
    color: '#e0e0e0',
    borderBottomRightRadius: 4,
    border: '1px solid rgba(79,195,247,0.1)',
  },
  assistantBubble: {
    background: 'rgba(22, 27, 44, 0.8)',
    color: '#e0e0e0',
    borderBottomLeftRadius: 4,
    border: '1px solid rgba(255,255,255,0.05)',
  },
  messageText: { whiteSpace: 'pre-wrap' },
  sourcesSection: {
    marginTop: 8,
    borderTop: '1px solid rgba(255,255,255,0.06)',
    paddingTop: 6,
  },
  sourcesToggle: {
    background: 'none',
    border: 'none',
    color: '#4fc3f7',
    cursor: 'pointer',
    fontSize: '0.76rem',
    padding: 0,
    fontWeight: 600,
  },
  sourcesList: {
    display: 'flex',
    flexDirection: 'column',
    gap: 6,
    marginTop: 6,
  },
  sourceCard: {
    background: 'rgba(255,255,255,0.03)',
    border: '1px solid rgba(255,255,255,0.04)',
    borderRadius: 8,
    padding: '0.5rem 0.65rem',
  },
  sourceHeader: {
    display: 'flex',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 4,
  },
  sourceBadge: {
    background: 'rgba(79,195,247,0.1)',
    color: '#4fc3f7',
    borderRadius: 4,
    padding: '1px 6px',
    fontSize: '0.68rem',
    fontWeight: 600,
    textTransform: 'uppercase' as const,
  },
  sourceScore: { fontSize: '0.68rem', color: '#5a6577' },
  sourceContent: {
    fontSize: '0.78rem',
    color: '#8892a4',
    lineHeight: 1.4,
    whiteSpace: 'pre-wrap',
  },
  loadingDots: { display: 'flex', gap: 4, padding: '2px 0' },
  dot: {
    fontSize: '0.7rem',
    color: '#4fc3f7',
    animation: 'chatPulse 1.2s infinite',
  },
  error: {
    background: 'rgba(244,67,54,0.08)',
    border: '1px solid rgba(244,67,54,0.25)',
    borderRadius: 10,
    padding: '0.55rem 0.85rem',
    marginBottom: '0.5rem',
    fontSize: '0.85rem',
    color: '#ef5350',
    flexShrink: 0,
    display: 'flex',
    alignItems: 'center',
  },
  inputArea: {
    display: 'flex',
    gap: 8,
    alignItems: 'flex-end',
    flexShrink: 0,
    paddingTop: 10,
    borderTop: '1px solid rgba(255,255,255,0.04)',
  },
  textarea: {
    flex: 1,
    background: 'rgba(22, 27, 44, 0.7)',
    border: '1px solid rgba(255,255,255,0.08)',
    borderRadius: 10,
    padding: '0.65rem 0.85rem',
    color: '#e0e0e0',
    fontSize: '0.9rem',
    resize: 'none',
    outline: 'none',
    fontFamily: 'inherit',
    lineHeight: 1.4,
    minHeight: 42,
    maxHeight: 120,
  },
  sendBtn: {
    width: 38,
    height: 38,
    borderRadius: 10,
    border: 'none',
    background: 'linear-gradient(135deg, #4fc3f7 0%, #0288d1 100%)',
    color: '#fff',
    cursor: 'pointer',
    fontSize: '1rem',
    fontWeight: 700,
    flexShrink: 0,
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    boxShadow: '0 2px 10px rgba(79,195,247,0.2)',
  },
}
