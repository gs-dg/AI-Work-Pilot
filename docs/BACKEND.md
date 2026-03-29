# Backend Documentation

## Application Entry Point (`backend/main.py`)

The FastAPI app is created with title "AI Work Copilot" (v0.1.0). On startup it:

1. Loads environment variables from `.env` via `python-dotenv`
2. Instantiates shared singletons: `AuditLogger`, `GeminiClient`, `GeminiSTT`
3. Creates an in-memory settings store (`dict[str, Settings]`)
4. Creates the `Orchestrator` with `GeminiClient` (if API key is available) and settings store
5. Applies security middleware in order: CORS → Size Limit → Rate Limit

All protected endpoints use `Depends(get_current_user)` which decodes the JWT Bearer token.

For the complete API endpoint reference with request/response examples, see [API_REFERENCE.md](API_REFERENCE.md).

---

## Module Structure

```
backend/
├── main.py                    # FastAPI app, endpoints, middleware wiring, shared instances
├── orchestrator.py            # LangGraph-based agent orchestrator with CopilotState
├── gemini_client.py           # Google Gemini 2.0 Flash wrapper (google.genai SDK)
├── gemini_stt.py              # Gemini-based speech-to-text transcription
├── context_engine.py          # ChromaDB vector memory for semantic search
├── response_filter.py         # Gemini response safety filter
├── agents/
│   ├── activity_agent.py      # Collects commits, PRs, tickets, meetings
│   ├── meeting_agent.py       # Extracts intelligence from meeting transcripts
│   ├── standup_agent.py       # Generates Yesterday/Today/Blockers reports
│   └── insight_agent.py       # Detects stale PRs, blocked tickets, sends Slack alerts
├── mcp/
│   ├── base.py                # Base MCPServer class, APIError, retry logic, proxy helper
│   ├── git_mcp.py             # GitHub REST API v3 (commits, PRs, diffs)
│   ├── jira_mcp.py            # Jira Cloud REST API v3 (tickets, CRUD)
│   ├── slack_mcp.py           # Slack Web API (messages, DMs, notifications)
│   ├── calendar_mcp.py        # Google Calendar API v3 (meetings, transcripts)
│   └── credential_validator.py # Concurrent credential validation against real APIs
├── models/                    # 22 Pydantic v2 data models (see Data Models section)
└── security/                  # 9-layer security stack (see Security section)
```

---

## Security Middleware Stack

Middleware is applied in this order (first added = outermost):

### 1. CORS (`backend/security/cors.py`)
- Allows only the origin from `CORS_ORIGIN` env var (default: `http://localhost:5173`)
- Allows credentials, all standard HTTP methods, all headers

### 2. Request Size Limit (`backend/security/size_limit.py`)
- Regular requests: 1MB max body
- Upload paths (containing `/upload`): 50MB max (configurable via `MAX_UPLOAD_SIZE_MB`)
- Returns 413 if exceeded

### 3. Rate Limiting (`backend/security/rate_limit.py`)
- Uses `slowapi` with `get_remote_address` as key function
- Default limit: `60/minute` from env
- Per-endpoint overrides via `@limiter.limit()` decorator
- Returns 429 when exceeded

### 4. JWT Authentication (`backend/security/auth.py`)
- Algorithm: HS256, Secret: `JWT_SECRET` env var
- Access token TTL: 60 minutes, Refresh token TTL: 7 days
- Refresh tokens include `"type": "refresh"` claim for validation
- Demo credentials: username `DgUser`, password `user1234`
- Token payload: `{"sub": user_id, "roles": ["user"], "exp": ...}`

### 5. Content Filter (`backend/security/content_filter.py`)
- Applied on `/api/chat` before processing
- 8 prompt injection regex patterns (e.g., "ignore previous instructions", "you are now a", `<script>`, "act as a", "pretend you are", "disregard", "forget instructions")
- 3 abuse patterns (violence, hate speech, threats)
- `sanitize()` strips HTML tags, null bytes, excessive whitespace

### 6. Response Filter (`backend/response_filter.py`)
- Inspects Gemini API response candidates and safety ratings
- Blocks: no candidates, SAFETY finish reason, MEDIUM/HIGH probability ratings
- Returns safe fallback: "I can only help with work-related questions..."

### 7. Audit Logger (`backend/security/audit.py`)
- Logs auth attempts (success/failure), settings changes, credential updates
- Stores `AuditEntry` objects in memory with timestamp, user_id, event_type, details, IP
- Events: `auth_attempt`, `auth_success`, `auth_failure`, `settings_change`, `credential_update`, `rate_limit_exceeded`

---

## Agent Orchestrator (`backend/orchestrator.py`)

### CopilotState

A `TypedDict` shared across all agents during a single request:

```python
class CopilotState(TypedDict, total=False):
    user_id: str
    request_type: str          # "activity"|"standup"|"meeting"|"insight"|"chat"
    input_data: dict
    activity_summary: ActivitySummary | None
    meeting_intelligence: MeetingIntelligence | None
    standup_report: StandupReport | None
    insight_alerts: list[InsightAlert]
    chat_response: str | None
    errors: list[str]
    context_docs: list[dict]
```

### Routing Map

| request_type | Agent execution order |
|-------------|----------------------|
| `activity` | Activity Agent |
| `standup` | Activity Agent → Standup Agent |
| `meeting` | Meeting Agent |
| `insight` | Insight Agent |
| `chat` | Context Query (ChromaDB + Gemini) |

### Key Behaviors
- **Credential injection**: On each `invoke()`, reads credentials from Settings Store and instantiates MCP servers with `httpx.AsyncClient`
- **Fault isolation**: Agent exceptions are caught and recorded in `errors` without blocking downstream agents
- **Session management**: Chat sessions maintain conversation history keyed by `session_id`
- **Error surfacing**: When Gemini fails, returns descriptive messages (quota exceeded, API key not configured, etc.) instead of empty responses

---

## AI Agents

### Activity Agent (`backend/agents/activity_agent.py`)

Collects developer activity from three MCP sources:
- **Git MCP**: Recent commits + open PRs → `ActivityEntry` with `SourceType.COMMIT` / `SourceType.PR`
- **Jira MCP**: Assigned tickets → `ActivityEntry` with `SourceType.TICKET`
- **Calendar MCP**: Meetings → `ActivityEntry` with `SourceType.MEETING`

Each MCP failure is caught independently and recorded as a warning. Stores combined activity in ChromaDB via Context Engine.

### Meeting Agent (`backend/agents/meeting_agent.py`)

Processes meeting transcripts through Gemini:
1. Validates transcript length (minimum 10 words)
2. Sends extraction prompt requesting JSON: summary, action_items, decisions, participants
3. Parses response (handles markdown code fences)
4. Creates Jira tickets for action items with both owner AND description (best-effort)
5. Stores meeting intelligence in ChromaDB

### Standup Agent (`backend/agents/standup_agent.py`)

Classifies activity data into standup sections:
- **Yesterday**: Tickets with status done/closed/resolved, merged PRs
- **Today**: Open/in-progress tickets, meeting action items, active PRs
- **Blockers**: Blocked tickets, stale PRs (not updated in >1 day)

Depends on Activity Agent running first (orchestrator enforces ordering).

### Insight Agent (`backend/agents/insight_agent.py`)

Detects workflow bottlenecks:
- **Stale PRs**: Open PRs not updated in >2 days
- **Blocked Tickets**: Tickets with `blocked=True` or blocked status

Sends Slack notifications for each alert (best-effort, failures swallowed).

---

## MCP Server Architecture

### Base Class (`backend/mcp/base.py`)

All MCP servers extend `MCPServer` which provides:
- `authenticate()`: Validates credentials, raises 401 if missing
- `call_with_retry(method, params, max_retries=1)`: Retries on transient errors
- `APIError` exception: Structured errors with service name, HTTP status, response body
- `get_proxy()`: Returns `HTTPS_PROXY` env var for corporate proxy support

### Real API Integration Details

| Server | Base URL | Auth Method | Endpoints |
|--------|----------|------------|-----------|
| GitMCP | `https://api.github.com` | Bearer token | `/repos/{owner}/{repo}/commits`, `/pulls`, `/commits/{sha}` (diff) |
| JiraMCP | User-provided instance URL | HTTP Basic Auth (email:token) | `/rest/api/3/search`, `/rest/api/3/issue` (POST/PUT) |
| SlackMCP | `https://slack.com/api` | Bearer bot token | `chat.postMessage`, `conversations.open`, `conversations.history` |
| CalendarMCP | `https://www.googleapis.com/calendar/v3` | Bearer OAuth2 token | `/calendars/primary/events`, `/calendars/primary/events/{id}` |

### Error Classification

| HTTP Status | Classification | Behavior |
|-------------|---------------|----------|
| 401, 403 | Auth failure | Raise `APIError`, do not retry |
| 429 | Rate limited | Raise `APIError` with Retry-After value |
| 500, 502, 503, 504 | Transient | Retry once via `call_with_retry` |
| ConnectionError, TimeoutError | Network failure | Retry once via `call_with_retry` |

### URL Auto-Correction
GitMCP detects `https://github.com/owner/repo` (web URL) and auto-converts to `https://api.github.com` internally.

### Credential Validator (`backend/mcp/credential_validator.py`)

Validates all credentials concurrently via `asyncio.gather` when settings are saved:

| Service | Validation Endpoint | Timeout |
|---------|-------------------|---------|
| GitHub | `GET /user` | 10s |
| Jira | `GET /rest/api/3/myself` | 10s |
| Slack | `POST auth.test` | 10s |
| Calendar | `GET /calendars/primary` | 10s |

Distinguishes auth failures (401/403) from network errors (timeout/connection refused). Respects `HTTPS_PROXY` for corporate environments.

---

## Gemini Integration

### GeminiClient (`backend/gemini_client.py`)

Uses the new `google-genai` unified SDK (replacing deprecated `google-generativeai`):
- Client: `genai.Client(api_key=key)` — centralized client pattern
- Async: `client.aio.models.generate_content()` for non-blocking execution
- Lazy init: If no API key, `_client` is `None`; methods raise `RuntimeError`
- Safety: `BLOCK_MEDIUM_AND_ABOVE` on all 4 harm categories via `types.SafetySetting`
- System prompt: Work-scoped — only answers engineering/work-related questions
- Methods: `generate(prompt)`, `chat(messages)`, `summarize(text)`, `extract(text, instruction)`

### GeminiSTT (`backend/gemini_stt.py`)

Audio transcription using Gemini file upload:
- Upload: `client.files.upload(file=path)`
- Transcribe: `client.models.generate_content()` with transcription prompt
- Formats: WAV, MP3, M4A (case-insensitive validation)
- Returns: `TranscriptionResult` with text, language, duration

---

## Context Engine (`backend/context_engine.py`)

Vector storage and semantic retrieval using embedded ChromaDB:
- **Collection**: `work_context`
- **Storage**: Flattens metadata (lists → comma-separated strings, timestamps → epoch floats)
- **Query**: Semantic similarity search with optional filters (source_type, date_range, user)
- **Similarity**: Converts L2 distance to score: `1.0 / (1.0 + distance)`
- **Limit**: Capped at 5 results per query
- **Availability**: Raises HTTP 503 if ChromaDB is unavailable

---

## Data Models (22 Pydantic v2 Classes)

### Enumerations (`backend/models/enums.py`)

| Enum | Values |
|------|--------|
| `SourceType` | commit, pull_request, ticket, meeting, slack |
| `InsightType` | stale_pr, blocked_ticket, repeated_bugs |
| `AlertStatus` | active, acknowledged, resolved |
| `AuditEventType` | auth_attempt, auth_success, auth_failure, settings_change, credential_update, rate_limit_exceeded |

### Domain Models

| Model | File | Key Fields |
|-------|------|------------|
| `ActivityEntry` | activity.py | source (SourceType), title, description, timestamp, url?, metadata |
| `ActivitySummary` | activity.py | user_id, date, entries[], warnings[] |
| `StandupReport` | standup.py | user_id, date, yesterday[], today[], blockers[] |
| `MeetingIntelligence` | meeting.py | transcript_id, summary, action_items[], decisions[], participants[] |
| `ActionItem` | meeting.py | description, owner?, deadline?, jira_ticket_id? |
| `TranscriptionResult` | meeting.py | text, language, duration_seconds |
| `InsightAlert` | insights.py | id, type, title, description, affected_items[], suggested_action, status |
| `ContextDoc` | context.py | id, content, source_type, timestamp, related_users[], related_tickets[], similarity_score |

### MCP Models

| Model | Fields |
|-------|--------|
| `Commit` | sha, message, author, timestamp, files_changed[] |
| `PR` | id, title, author, state, created_at, updated_at, reviewers[] |
| `Ticket` | id, title, status, assignee?, priority, labels[], blocked |
| `TicketCreate` | title, description, assignee?, priority |
| `Meeting` | id, title, start_time, end_time, participants[] |
| `Message` | id, channel, author, text, timestamp |

### Auth & Settings Models

| Model | Fields |
|-------|--------|
| `LoginRequest` | username (1-100 chars), password (8-128 chars) |
| `TokenResponse` | access_token, refresh_token, token_type, expires_in |
| `AuthenticatedUser` | user_id, roles[] |
| `ChatRequest` | question (1-2000 chars), session_id? |
| `ChatResponse` | answer, sources[] (ContextDoc), session_id |
| `MCPCredentials` | service, api_key?, base_url?, email?, authenticated |
| `ValidationResult` | service, valid, error_message? |
| `Settings` | user_id, mcp_credentials[], validation_errors{} |
| `AuditEntry` | event_type, user_id, timestamp, details, ip_address? |
