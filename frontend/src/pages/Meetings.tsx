import { useState, useRef } from 'react'
import { apiFetch } from '../api'

interface ActionItem { description: string; owner: string | null; deadline: string | null; jira_ticket_id: string | null }
interface MeetingIntelligence { transcript_id: string; summary: string; action_items: ActionItem[]; decisions: string[]; participants: string[]; meeting_date: string | null }
type TabMode = 'upload' | 'transcript'
const ALLOWED_EXTENSIONS = ['wav', 'mp3', 'm4a']
const MAX_FILE_SIZE = 50 * 1024 * 1024
const MAX_TRANSCRIPT_LENGTH = 100000

function getFileExtension(name: string): string { return name.toLowerCase().split('.').pop() || '' }
function validateFile(file: File): string | null {
  const ext = getFileExtension(file.name)
  if (!ALLOWED_EXTENSIONS.includes(ext)) return `Unsupported format ".${ext}". Accepted: WAV, MP3, M4A.`
  if (file.size > MAX_FILE_SIZE) return `File too large (${(file.size / 1024 / 1024).toFixed(1)}MB). Max 50MB.`
  return null
}

export default function Meetings() {
  const [tab, setTab] = useState<TabMode>('upload')
  const [file, setFile] = useState<File | null>(null)
  const [fileError, setFileError] = useState('')
  const [transcript, setTranscript] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState<MeetingIntelligence | null>(null)
  const [dragOver, setDragOver] = useState(false)
  const fileInputRef = useRef<HTMLInputElement>(null)

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setFileError('')
    const selected = e.target.files?.[0] || null
    if (selected) { const err = validateFile(selected); if (err) { setFileError(err); setFile(null); return } }
    setFile(selected)
  }

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault()
    setDragOver(false)
    const dropped = e.dataTransfer.files?.[0]
    if (dropped) {
      const err = validateFile(dropped)
      if (err) { setFileError(err); setFile(null); return }
      setFileError('')
      setFile(dropped)
    }
  }

  const handleUpload = async () => {
    if (!file) return
    const err = validateFile(file)
    if (err) { setFileError(err); return }
    setLoading(true); setError(''); setResult(null)
    try {
      const formData = new FormData()
      formData.append('file', file)
      const res = await apiFetch('/api/meetings/upload', { method: 'POST', body: formData })
      if (!res.ok) { const body = await res.json().catch(() => ({ detail: 'Upload failed' })); throw new Error(body.detail || 'Upload failed') }
      setResult(await res.json())
    } catch (e: unknown) { setError(e instanceof Error ? e.message : 'Upload failed') }
    finally { setLoading(false) }
  }

  const handleProcess = async () => {
    if (!transcript.trim()) return
    setLoading(true); setError(''); setResult(null)
    try {
      const res = await apiFetch('/api/meetings/process', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ transcript: transcript.trim() }) })
      if (!res.ok) { const body = await res.json().catch(() => ({ detail: 'Processing failed' })); throw new Error(body.detail || 'Processing failed') }
      setResult(await res.json())
    } catch (e: unknown) { setError(e instanceof Error ? e.message : 'Processing failed') }
    finally { setLoading(false) }
  }

  return (
    <div style={{ animation: 'fadeIn 0.4s ease-out' }}>
      <div style={S.header}>
        <div>
          <h1 style={S.title}>Meeting Intelligence</h1>
          <p style={S.subtitle}>Upload audio or paste transcripts for AI analysis</p>
        </div>
      </div>

      {/* Tabs */}
      <div style={S.tabBar}>
        {(['upload', 'transcript'] as TabMode[]).map((t) => (
          <button
            key={t}
            style={tab === t ? S.tabActive : S.tab}
            onClick={() => setTab(t)}
          >
            <span style={{ marginRight: 6 }}>{t === 'upload' ? '🎙️' : '📄'}</span>
            {t === 'upload' ? 'Upload Audio' : 'Paste Transcript'}
          </button>
        ))}
      </div>

      {tab === 'upload' && (
        <div style={S.card}>
          <div
            style={{
              ...S.dropZone,
              borderColor: dragOver ? '#4fc3f7' : 'rgba(255,255,255,0.08)',
              background: dragOver ? 'rgba(79,195,247,0.06)' : 'rgba(255,255,255,0.02)',
            }}
            onDragOver={(e) => { e.preventDefault(); setDragOver(true) }}
            onDragLeave={() => setDragOver(false)}
            onDrop={handleDrop}
            onClick={() => fileInputRef.current?.click()}
          >
            <div style={S.dropIcon}>🎵</div>
            <div style={S.dropTitle}>Drop audio file here or click to browse</div>
            <div style={S.dropHint}>WAV, MP3, M4A — max 50MB</div>
            <input ref={fileInputRef} type="file" accept=".wav,.mp3,.m4a" onChange={handleFileChange} style={{ display: 'none' }} />
          </div>
          {fileError && <div style={S.fieldError}>⚠ {fileError}</div>}
          {file && !fileError && (
            <div style={S.fileInfo}>
              <span style={S.fileIcon}>🎵</span>
              <span style={S.fileName}>{file.name}</span>
              <span style={S.fileSize}>{(file.size / 1024 / 1024).toFixed(1)}MB</span>
            </div>
          )}
          <button style={!file || !!fileError || loading ? S.btnOff : S.btn} disabled={!file || !!fileError || loading} onClick={handleUpload}>
            {loading ? (<span style={{ display: 'flex', alignItems: 'center', gap: 8 }}><span style={S.spinner} />Processing…</span>) : '🚀 Upload & Analyze'}
          </button>
        </div>
      )}

      {tab === 'transcript' && (
        <div style={S.card}>
          <label style={S.label}>Paste meeting transcript</label>
          <textarea style={S.textarea} rows={8} placeholder="Paste your meeting transcript here…" value={transcript} onChange={(e) => setTranscript(e.target.value.slice(0, MAX_TRANSCRIPT_LENGTH))} />
          <div style={S.charCount}>{transcript.length.toLocaleString()} / {MAX_TRANSCRIPT_LENGTH.toLocaleString()}</div>
          <button style={!transcript.trim() || loading ? S.btnOff : S.btn} disabled={!transcript.trim() || loading} onClick={handleProcess}>
            {loading ? (<span style={{ display: 'flex', alignItems: 'center', gap: 8 }}><span style={S.spinner} />Processing…</span>) : '🚀 Analyze Transcript'}
          </button>
        </div>
      )}

      {loading && (
        <div style={S.loadingBar}>
          <div style={S.loadingBarInner} />
        </div>
      )}
      {error && <div style={S.error}><span style={{ marginRight: 6 }}>⚠</span>{error}</div>}
      {result && <Results data={result} />}
    </div>
  )
}

function Results({ data }: { data: MeetingIntelligence }) {
  return (
    <div style={{ marginTop: '1.25rem', display: 'flex', flexDirection: 'column', gap: '1rem', animation: 'fadeIn 0.4s ease-out' }}>
      {/* Summary */}
      <div style={S.card}>
        <div style={S.resultHeader}>
          <span style={S.resultIcon}>📋</span>
          <h2 style={S.cardTitle}>Summary</h2>
        </div>
        <p style={S.summaryText}>{data.summary}</p>
        {data.meeting_date && <div style={S.meta}>📅 {new Date(data.meeting_date).toLocaleDateString()}</div>}
      </div>

      {/* Action Items */}
      <div style={S.card}>
        <div style={S.resultHeader}>
          <span style={S.resultIcon}>✅</span>
          <h2 style={S.cardTitle}>Action Items</h2>
          {data.action_items.length > 0 && <span style={S.countBadge}>{data.action_items.length}</span>}
        </div>
        {data.action_items.length === 0 ? <p style={S.empty}>No action items extracted</p> : (
          <div style={S.tableWrap}>
            <table style={S.table}>
              <thead><tr>
                <th style={S.th}>Description</th><th style={S.th}>Owner</th><th style={S.th}>Deadline</th><th style={S.th}>Jira</th>
              </tr></thead>
              <tbody>
                {data.action_items.map((item, i) => (
                  <tr key={i}>
                    <td style={S.td}>{item.description}</td>
                    <td style={S.td}>{item.owner || '—'}</td>
                    <td style={S.td}>{item.deadline ? new Date(item.deadline).toLocaleDateString() : '—'}</td>
                    <td style={S.td}>{item.jira_ticket_id ? <span style={S.jiraBadge}>{item.jira_ticket_id}</span> : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Decisions */}
      <div style={S.card}>
        <div style={S.resultHeader}>
          <span style={S.resultIcon}>⚖️</span>
          <h2 style={S.cardTitle}>Decisions</h2>
        </div>
        {data.decisions.length === 0 ? <p style={S.empty}>No decisions extracted</p> : (
          <ul style={S.bulletList}>{data.decisions.map((d, i) => <li key={i} style={S.bulletItem}>{d}</li>)}</ul>
        )}
      </div>

      {/* Participants */}
      {data.participants.length > 0 && (
        <div style={S.card}>
          <div style={S.resultHeader}>
            <span style={S.resultIcon}>👥</span>
            <h2 style={S.cardTitle}>Participants</h2>
          </div>
          <div style={S.participantList}>
            {data.participants.map((p, i) => <span key={i} style={S.participantBadge}>{p}</span>)}
          </div>
        </div>
      )}
    </div>
  )
}

const S: Record<string, React.CSSProperties> = {
  header: { marginBottom: '1.5rem' },
  title: { margin: 0, fontSize: '1.5rem', fontWeight: 700, color: '#fff', letterSpacing: '-0.02em' },
  subtitle: { margin: '0.2rem 0 0', fontSize: '0.85rem', color: '#5a6577' },
  tabBar: { display: 'flex', gap: 4, marginBottom: '1.25rem' },
  tab: {
    padding: '0.55rem 1.2rem', borderRadius: 8, background: 'rgba(255,255,255,0.03)',
    border: '1px solid rgba(255,255,255,0.06)', color: '#8892a4', cursor: 'pointer',
    fontSize: '0.84rem', fontWeight: 500, display: 'flex', alignItems: 'center',
  },
  tabActive: {
    padding: '0.55rem 1.2rem', borderRadius: 8, background: 'rgba(79,195,247,0.08)',
    border: '1px solid rgba(79,195,247,0.3)', color: '#4fc3f7', cursor: 'pointer',
    fontSize: '0.84rem', fontWeight: 600, display: 'flex', alignItems: 'center',
  },
  card: {
    background: 'rgba(22, 27, 44, 0.7)', backdropFilter: 'blur(12px)',
    border: '1px solid rgba(255,255,255,0.05)', borderRadius: 14, padding: '1.35rem',
  },
  dropZone: {
    border: '2px dashed rgba(255,255,255,0.08)', borderRadius: 12, padding: '2.5rem 1.5rem',
    display: 'flex', flexDirection: 'column' as const, alignItems: 'center', justifyContent: 'center',
    cursor: 'pointer', transition: 'all 0.2s ease', marginBottom: '1rem',
  },
  dropIcon: { fontSize: '2rem', marginBottom: 8 },
  dropTitle: { fontSize: '0.92rem', fontWeight: 600, color: '#e0e0e0', marginBottom: 4 },
  dropHint: { fontSize: '0.78rem', color: '#5a6577' },
  fileInfo: {
    display: 'flex', alignItems: 'center', gap: 8, padding: '0.6rem 0.8rem',
    background: 'rgba(129,199,132,0.06)', border: '1px solid rgba(129,199,132,0.15)',
    borderRadius: 8, marginBottom: '1rem',
  },
  fileIcon: { fontSize: '1rem' },
  fileName: { fontSize: '0.85rem', color: '#81c784', fontWeight: 500, flex: 1 },
  fileSize: { fontSize: '0.75rem', color: '#5a6577' },
  fieldError: { color: '#ef5350', fontSize: '0.82rem', marginBottom: '0.75rem', display: 'flex', alignItems: 'center', gap: 4 },
  label: { display: 'block', marginBottom: '0.5rem', fontSize: '0.85rem', color: '#8892a4' },
  textarea: {
    width: '100%', background: 'rgba(255,255,255,0.03)', border: '1px solid rgba(255,255,255,0.08)',
    borderRadius: 8, color: '#e0e0e0', padding: '0.7rem 0.85rem', fontSize: '0.85rem',
    resize: 'vertical' as const, fontFamily: 'inherit', boxSizing: 'border-box' as const,
    lineHeight: 1.5,
  },
  charCount: { textAlign: 'right' as const, fontSize: '0.72rem', color: '#4a5568', marginTop: 4, marginBottom: 8 },
  btn: {
    padding: '0.55rem 1.4rem', borderRadius: 8, border: 'none',
    background: 'linear-gradient(135deg, #4fc3f7 0%, #29b6f6 50%, #0288d1 100%)',
    color: '#fff', cursor: 'pointer', fontSize: '0.85rem', fontWeight: 700,
    boxShadow: '0 2px 12px rgba(79,195,247,0.2)',
  },
  btnOff: {
    padding: '0.55rem 1.4rem', borderRadius: 8, border: 'none',
    background: 'rgba(255,255,255,0.06)', color: '#4a5568', cursor: 'not-allowed',
    fontSize: '0.85rem', fontWeight: 600,
  },
  spinner: {
    display: 'inline-block', width: 14, height: 14,
    border: '2px solid rgba(255,255,255,0.3)', borderTopColor: '#fff',
    borderRadius: '50%', animation: 'spin 0.6s linear infinite',
  },
  loadingBar: {
    height: 3, borderRadius: 2, background: 'rgba(79,195,247,0.1)',
    marginTop: '1rem', overflow: 'hidden',
  },
  loadingBarInner: {
    height: '100%', width: '40%', borderRadius: 2,
    background: 'linear-gradient(90deg, #4fc3f7, #29b6f6, #4fc3f7)',
    backgroundSize: '200% 100%', animation: 'shimmer 1.5s infinite',
  },
  error: {
    background: 'rgba(244,67,54,0.08)', border: '1px solid rgba(244,67,54,0.25)',
    borderRadius: 10, padding: '0.65rem 1rem', marginTop: '1rem',
    fontSize: '0.85rem', color: '#ef5350', display: 'flex', alignItems: 'center',
  },
  resultHeader: { display: 'flex', alignItems: 'center', gap: 8, marginBottom: '0.85rem' },
  resultIcon: { fontSize: '1rem' },
  cardTitle: { margin: 0, fontSize: '1rem', fontWeight: 600, color: '#fff' },
  countBadge: {
    background: 'rgba(79,195,247,0.12)', color: '#4fc3f7', borderRadius: 12,
    padding: '2px 10px', fontSize: '0.72rem', fontWeight: 700, marginLeft: 'auto',
  },
  empty: { color: '#5a6577', fontSize: '0.88rem', margin: 0 },
  summaryText: { color: '#ccc', fontSize: '0.9rem', lineHeight: 1.65, margin: 0 },
  meta: { color: '#5a6577', fontSize: '0.78rem', marginTop: 10 },
  tableWrap: { overflowX: 'auto' as const },
  table: { width: '100%', borderCollapse: 'collapse' as const, fontSize: '0.85rem' },
  th: {
    textAlign: 'left' as const, padding: '0.55rem 0.7rem',
    borderBottom: '1px solid rgba(255,255,255,0.06)', color: '#4fc3f7',
    fontWeight: 600, fontSize: '0.78rem', textTransform: 'uppercase' as const,
    letterSpacing: '0.03em',
  },
  td: {
    padding: '0.55rem 0.7rem', borderBottom: '1px solid rgba(255,255,255,0.03)',
    color: '#ccc', verticalAlign: 'top' as const,
  },
  jiraBadge: {
    background: 'rgba(79,195,247,0.1)', color: '#4fc3f7', borderRadius: 4,
    padding: '2px 7px', fontSize: '0.75rem', fontWeight: 600,
  },
  bulletList: { margin: 0, paddingLeft: 18, display: 'flex', flexDirection: 'column' as const, gap: 6 },
  bulletItem: { fontSize: '0.85rem', color: '#ccc', lineHeight: 1.5 },
  participantList: { display: 'flex', flexWrap: 'wrap' as const, gap: 8 },
  participantBadge: {
    background: 'rgba(129,199,132,0.1)', color: '#81c784', borderRadius: 6,
    padding: '4px 12px', fontSize: '0.82rem', fontWeight: 500,
  },
}
