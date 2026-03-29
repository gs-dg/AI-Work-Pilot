# API Reference

Base URL: `http://localhost:8000`

All protected endpoints require `Authorization: Bearer <access_token>` header.

---

## Health Check

### `GET /health`

No authentication required.

**Response** `200 OK`
```json
{ "status": "ok" }
```

---

## Authentication

### `POST /api/auth/login`

Rate limit: 10/minute. Audit logged.

**Request Body**
```json
{
  "username": "DgUser",
  "password": "user1234"
}
```

| Field | Type | Constraints |
|-------|------|-------------|
| username | string | 1-100 characters |
| password | string | 8-128 characters |

**Response** `200 OK`
```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIs...",
  "refresh_token": "eyJhbGciOiJIUzI1NiIs...",
  "token_type": "bearer",
  "expires_in": 3600
}
```

**Error** `401 Unauthorized`
```json
{ "detail": "Invalid credentials" }
```

---

### `POST /api/auth/refresh`

Rate limit: 10/minute.

**Request Body**
```json
{
  "refresh_token": "eyJhbGciOiJIUzI1NiIs..."
}
```

**Response** `200 OK` — Same shape as login response (new access + refresh tokens).

**Errors**
- `401` — "Refresh token has expired"
- `401` — "Invalid refresh token"

---

## Activity

### `POST /api/activity/summary`

Requires JWT. Collects activity from Git, Jira, and Calendar MCP servers.

**Request Body**: None (empty POST)

**Response** `200 OK`
```json
{
  "user_id": "DgUser",
  "date": "2025-01-15T10:30:00Z",
  "entries": [
    {
      "source": "commit",
      "title": "fix: resolve race condition in websocket handler",
      "description": "Commit a1b2c3d by alice",
      "timestamp": "2025-01-15T10:30:00Z",
      "url": null,
      "metadata": {
        "sha": "a1b2c3d",
        "author": "alice",
        "files_changed": ["backend/ws/handler.py"]
      }
    }
  ],
  "warnings": []
}
```

`entries[].source` values: `commit`, `pull_request`, `ticket`, `meeting`, `slack`

---

## Standup

### `POST /api/standup/generate`

Requires JWT. Runs Activity_Agent first, then Standup_Agent.

**Request Body**: None (empty POST)

**Response** `200 OK`
```json
{
  "user_id": "DgUser",
  "date": "2025-01-15T10:30:00Z",
  "yesterday": [
    "fix: resolve race condition in websocket handler"
  ],
  "today": [
    "Implement retry logic for MCP transient failures",
    "Add unit tests for context engine filters"
  ],
  "blockers": [
    "Investigate flaky CI pipeline on main branch"
  ]
}
```

---

## Meetings

### `POST /api/meetings/upload`

Requires JWT. Rate limit: 5/minute. Max file size: 50MB.

**Request**: `multipart/form-data` with `file` field.

Accepted formats: `.wav`, `.mp3`, `.m4a`

**Response** `200 OK` — `MeetingIntelligence` (see below)

**Errors**
- `400` — "Unsupported audio format. Supported formats: WAV, MP3, M4A"
- `422` — "Audio transcription failed: ..."

---

### `POST /api/meetings/process`

Requires JWT. Processes a text transcript.

**Request Body**
```json
{
  "transcript": "Alice: Let's review the sprint backlog..."
}
```

| Field | Type | Constraints |
|-------|------|-------------|
| transcript | string | 1-100,000 characters, minimum 10 words |

**Response** `200 OK`
```json
{
  "transcript_id": "550e8400-e29b-41d4-a716-446655440000",
  "summary": "Sprint planning meeting discussing backlog priorities...",
  "action_items": [
    {
      "description": "Fix CI by Thursday",
      "owner": "alice",
      "deadline": "2025-01-16T00:00:00Z",
      "jira_ticket_id": "WORK-A1B2"
    }
  ],
  "decisions": [
    "Prioritize CI stability over new features this sprint"
  ],
  "participants": ["alice", "bob", "carol", "dave"],
  "meeting_date": "2025-01-15T10:30:00Z"
}
```

**Error** `400` — "Transcript too short. Must contain at least 10 words."

---

## Chat

### `POST /api/chat`

Requires JWT. Rate limit: 10/minute. Content filtered.

**Request Body**
```json
{
  "question": "What were the action items from today's sprint planning?",
  "session_id": "optional-session-id"
}
```

| Field | Type | Constraints |
|-------|------|-------------|
| question | string | 1-2,000 characters |
| session_id | string? | Optional, auto-generated if omitted |

**Response** `200 OK`
```json
{
  "answer": "Based on the sprint planning meeting, the action items were...",
  "sources": [
    {
      "id": "doc-123",
      "content": "Meeting summary: Sprint planning...",
      "source_type": "meeting",
      "timestamp": "2025-01-15T10:30:00Z",
      "related_users": ["alice", "bob"],
      "related_tickets": ["WORK-1024"],
      "similarity_score": 0.87
    }
  ],
  "session_id": "550e8400-e29b-41d4-a716-446655440000"
}
```

**Error** `400` — "Input rejected by content filter" (prompt injection detected)

---

## Insights

### `GET /api/insights/alerts`

Requires JWT. Returns active workflow bottleneck alerts.

**Response** `200 OK`
```json
[
  {
    "id": "alert-001",
    "type": "stale_pr",
    "title": "Stale PR: Refactor context engine query filters",
    "description": "PR PR-139 has not been updated since 2025-01-13T09:30:00Z.",
    "affected_items": ["PR-139"],
    "suggested_action": "Request a review or close the PR.",
    "status": "active",
    "created_at": "2025-01-15T10:30:00Z"
  }
]
```

`type` values: `stale_pr`, `blocked_ticket`, `repeated_bugs`
`status` values: `active`, `acknowledged`, `resolved`

---

## Settings

### `GET /api/settings`

Requires JWT. Returns current user's MCP credentials.

**Response** `200 OK`
```json
{
  "user_id": "DgUser",
  "mcp_credentials": [
    {
      "service": "Git",
      "api_key": null,
      "base_url": null,
      "email": null,
      "authenticated": false
    }
  ],
  "validation_errors": {}
}
```

---

### `PUT /api/settings`

Requires JWT. Audit logged. Updates MCP credentials and validates them concurrently against real APIs.

**Request Body**
```json
{
  "user_id": "current",
  "mcp_credentials": [
    {
      "service": "Git",
      "api_key": "ghp_xxxxxxxxxxxx",
      "base_url": "https://github.com/owner/repo",
      "email": null,
      "authenticated": false
    },
    {
      "service": "Jira",
      "api_key": "jira-api-token",
      "base_url": "https://myorg.atlassian.net",
      "email": "user@company.com",
      "authenticated": false
    },
    {
      "service": "Slack",
      "api_key": "xoxb-slack-bot-token",
      "base_url": null,
      "email": null,
      "authenticated": false
    },
    {
      "service": "Calendar",
      "api_key": "oauth2-access-token",
      "base_url": null,
      "email": null,
      "authenticated": false
    }
  ]
}
```

**Response** `200 OK` — Returns saved Settings with validation results:
```json
{
  "user_id": "DgUser",
  "mcp_credentials": [
    {
      "service": "Git",
      "api_key": "ghp_xxxxxxxxxxxx",
      "base_url": "https://github.com/owner/repo",
      "email": null,
      "authenticated": true
    },
    {
      "service": "Slack",
      "api_key": "xoxb-slack-bot-token",
      "base_url": null,
      "email": null,
      "authenticated": false
    }
  ],
  "validation_errors": {
    "Slack": "Slack auth failed — invalid_auth"
  }
}
```

---

## Error Responses

All errors follow FastAPI's standard format:

```json
{
  "detail": "Error message here"
}
```

| Status | Meaning |
|--------|---------|
| 400 | Bad request (validation, content filter, short transcript) |
| 401 | Unauthorized (invalid/expired/missing token) |
| 413 | Request body too large |
| 422 | Unprocessable entity (transcription failure) |
| 429 | Rate limit exceeded |
| 500 | Internal server error (agent failure) |
| 503 | Service unavailable (ChromaDB failure) |
