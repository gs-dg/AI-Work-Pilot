# Frontend Documentation

## Technology Stack

| Component | Technology | Version |
|-----------|-----------|---------|
| UI Framework | React | 19.1 |
| Language | TypeScript | 5.8 |
| Build Tool | Vite | 6.3 |
| Routing | React Router | 7.6 |
| Styling | Inline CSS-in-JS (no framework) | — |
| Font | Inter (Google Fonts) | — |

## Vite Configuration (`frontend/vite.config.ts`)

- Plugin: `@vitejs/plugin-react`
- Dev server port: 5173
- Proxy: `/api` → `http://localhost:8000` (backend) — eliminates CORS issues in development

---

## Module Structure

```
frontend/src/
├── main.tsx                    # React DOM root with BrowserRouter + AuthProvider
├── App.tsx                     # Route definitions (public + protected)
├── api.ts                      # Token management, login, refresh, apiFetch helper
├── context/
│   └── AuthContext.tsx          # Auth state provider (user, login, logout)
├── components/
│   ├── Layout.tsx              # Fixed sidebar navigation + scrollable main content
│   └── ProtectedRoute.tsx      # JWT auth guard, redirects to /login
└── pages/
    ├── Login.tsx               # Login form with glassmorphism design
    ├── Dashboard.tsx           # Activity summary, standup report, insight alerts
    ├── Meetings.tsx            # Audio upload + transcript processing + intelligence display
    ├── Chat.tsx                # Context-aware chat with source attribution
    └── Settings.tsx            # MCP credential management with validation feedback
```

---

## Routing

| Path | Component | Auth Required |
|------|-----------|---------------|
| `/login` | Login | No |
| `/` | Dashboard | Yes |
| `/meetings` | Meetings | Yes |
| `/chat` | Chat | Yes |
| `/settings` | Settings | Yes |

Protected routes are wrapped in `<ProtectedRoute>` which checks `isAuthenticated` from AuthContext. Unauthenticated users are redirected to `/login`.

---

## Authentication Flow

### AuthContext (`frontend/src/context/AuthContext.tsx`)
Provides: `user`, `token`, `isAuthenticated`, `login()`, `logout()`

### API Layer (`frontend/src/api.ts`)
Token storage is in-memory JavaScript variables (not localStorage) for XSS protection:
- `login(username, password)` — POST `/api/auth/login`, stores tokens in memory
- `refreshToken()` — POST `/api/auth/refresh`, rotates both tokens
- `apiFetch(url, options)` — Wrapper around `fetch()` that injects `Authorization: Bearer` header
- `logout()` — Clears both tokens from memory

### ProtectedRoute (`frontend/src/components/ProtectedRoute.tsx`)
If `!isAuthenticated`, renders `<Navigate to="/login" replace />`. Otherwise renders `<Outlet />`.

---

## Layout (`frontend/src/components/Layout.tsx`)

Viewport-locked layout:
- Outer container: `height: 100vh`, `width: 100vw`, `overflow: hidden`
- Sidebar: `position: fixed`, `height: 100vh`, `width: 240px`, non-scrollable
  - Brand: ⚡ icon + "AI Copilot / Work Assistant"
  - Navigation: 📊 Dashboard, 🎙️ Meetings, 💬 Chat, ⚙️ Settings (active = blue left border)
  - User section: avatar (first letter), username, "Developer" role, Sign Out button
- Main content: `margin-left: 240px`, `overflow-y: auto` — only this area scrolls

---

## Pages

### Login
- Dark gradient background with decorative ambient glow orbs
- Glassmorphism card with blurred backdrop
- Demo credentials hint: `DgUser` / `user1234`
- Loading state: spinner + "Signing in…"
- Error state: red alert box
- On success: navigates to `/`

### Dashboard
Fetches three endpoints in parallel on mount via `Promise.allSettled`:
- `POST /api/activity/summary` → Activity Summary card (entries with source icons and badges)
- `POST /api/standup/generate` → Standup Report card (Yesterday/Today/Blockers with colored dots, click-to-edit, copy-to-clipboard)
- `GET /api/insights/alerts` → Insight Alerts card (type icons, suggested actions)
- Refresh button to re-fetch all data
- Empty states with descriptive icons

### Meetings
Two tabs: Upload Audio / Paste Transcript

Upload Audio:
- Drag-and-drop zone with click-to-browse fallback
- Client-side validation: extension (WAV/MP3/M4A), size (max 50MB)
- Sends `FormData` to `POST /api/meetings/upload`

Paste Transcript:
- Textarea with 100,000 character limit and live counter
- Sends JSON to `POST /api/meetings/process`

Results: Summary card, action items table (owner, deadline, Jira ID), decisions list, participant badges. Loading: shimmer progress bar.

### Chat
- Fixed-height container: `calc(100vh - 3.5rem)` filling available viewport
- Messages area: scrollable with hidden scrollbar thumb (`.hide-scrollbar` CSS class)
- User bubbles (right, blue tint) and assistant bubbles (left, dark)
- Avatar indicators: ⚡ for bot, "You" for user
- Auto-scroll to bottom on new messages
- Textarea: Enter to send, Shift+Enter for newline, 2000 char limit
- Source expansion: collapsible cards showing source_type, similarity score, content
- Session management: maintains `session_id` for multi-turn conversations
- "New Chat" button to reset session
- Loading: animated pulsing dots (●●●)

### Settings
- 2×2 grid layout: Git & Jira in row 1, Slack & Calendar in row 2
- Per-service card: emoji icon, service name, connection status pill (green "Connected" / red "Failed" / gray "Not connected")
- API Key field with show/hide toggle (🙈/👁️)
- Base URL field (Git and Jira only) with service-specific placeholders
- Email field (Jira only)
- "Save & Validate" button — validates all credentials concurrently
- Per-service validation error messages displayed below failed cards
- Loading spinner per card during validation

---

## Design System

### Color Palette

| Token | Value | Usage |
|-------|-------|-------|
| Background | `#0a0a1a` | Page background |
| Card | `rgba(22, 27, 44, 0.7)` | Card backgrounds with `backdrop-filter: blur(12px)` |
| Primary | `#4fc3f7` | Buttons, links, accents |
| Primary gradient | `#4fc3f7 → #29b6f6 → #0288d1` | Buttons, brand icon |
| Success | `#81c784` / `#66bb6a` | Connected status, suggestions |
| Error | `#ef5350` | Error messages, blockers |
| Warning | `#ffa726` | Alerts, warnings |
| Text primary | `#fff` / `#e0e0e0` | Headings, body text |
| Text secondary | `#8892a4` | Labels, descriptions |
| Text muted | `#5a6577` | Timestamps, hints |

### Animations (defined in `frontend/index.html`)

| Name | Effect |
|------|--------|
| `fadeIn` | Opacity 0→1 + translateY 8px→0 |
| `slideIn` | Opacity 0→1 + translateX -12px→0 |
| `pulse` | Opacity 0.4→1→0.4 |
| `shimmer` | Background position -200%→200% |
| `spin` | Rotate 0→360deg |
| `chatPulse` | Opacity 0.3→1→0.3 (typing dots) |
| `gradientShift` | Background position 0%→100%→0% |

### Global Styles
- Custom scrollbar: 6px width, blue accent thumb
- `.hide-scrollbar`: Hides scrollbar thumb while preserving scroll (used on chat messages)
- Focus states: blue border + blue box-shadow ring
- Button hover: brightness + translateY(-1px)
- Selection: blue highlight

### Common Patterns
- Glassmorphism: `backdrop-filter: blur(12-20px)` + semi-transparent background + subtle border
- Cards: 14px border-radius, 1.35rem padding
- Buttons: gradient background, 8-10px border-radius
