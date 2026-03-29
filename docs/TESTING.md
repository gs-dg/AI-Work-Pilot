# Testing Documentation

## Overview

The test suite consists of 288 unit tests and 44 property-based tests (332 total), using pytest with Hypothesis for property-based testing. All tests run fully offline with no network access.

```bash
python -m pytest tests/ -v --tb=short        # All 332 tests
python -m pytest tests/unit/ -v --tb=short    # 288 unit tests
python -m pytest tests/property/ -v --tb=short # 44 property tests
```

---

## Directory Structure

```
tests/
├── conftest.py                          # 15+ shared Hypothesis strategies
├── unit/                                # 288 unit tests across 14 files
│   ├── test_activity_agent.py           # Activity collection, warnings, entry validation, ChromaDB storage
│   ├── test_api_endpoints.py            # All 11 API endpoints (auth, CRUD, error cases)
│   ├── test_auth.py                     # JWT login, token creation, validation, refresh, expiry
│   ├── test_content_filter.py           # Prompt injection (8 patterns), abuse (3 patterns), sanitization
│   ├── test_context_engine.py           # ChromaDB store/retrieve, metadata, filtering, ranking
│   ├── test_gemini_guardrails.py        # Safety settings, system prompt, generate/summarize/extract
│   ├── test_gemini_stt.py              # Format validation (accepted/rejected), transcription success/error
│   ├── test_insight_agent.py            # Stale PR detection, blocked tickets, Slack notifications
│   ├── test_mcp_servers.py              # All 4 MCP servers: auth checks, dispatch, return types
│   ├── test_meeting_agent.py            # Extraction, Jira gating, short transcript rejection, storage
│   ├── test_security.py                 # Audit logger, rate limiting, CORS, size limits
│   ├── test_size_limit.py              # Request body size enforcement (regular vs upload)
│   └── test_standup_agent.py            # Yesterday/Today/Blockers classification, empty data, state
└── property/                            # 44 property-based tests across 9 files
    ├── test_activity_agent_props.py     # Entry categorization, MCP unavailability warnings
    ├── test_api_props.py                # Audio format validation, chat source citation, no-context response
    ├── test_context_engine_props.py     # Round-trip, metadata preservation, ranking, filter compliance
    ├── test_insight_agent_props.py      # Detection thresholds, Slack notification per alert
    ├── test_mcp_props.py                # Auth error identification, transient retry behavior
    ├── test_meeting_agent_props.py      # Intelligence structure, Jira gating, short transcript rejection
    ├── test_orchestrator_props.py       # Dependency ordering, session persistence, partial failure
    ├── test_security_props.py           # Rate limiting, auth enforcement, key non-exposure, injection, abuse, audit
    └── test_standup_agent_props.py      # Section placement correctness
```

---

## Mocking Strategy

All external dependencies are mocked — no test makes real network requests:

| Dependency | Mock Approach |
|-----------|--------------|
| Gemini Client | `@patch("backend.gemini_client.genai")` — mocks `genai.Client` and `client.aio.models.generate_content` via `AsyncMock` |
| Gemini STT | `@patch("backend.gemini_stt.genai")` — mocks `client.files.upload` and `client.models.generate_content` |
| MCP HTTP calls | `unittest.mock.patch` on `httpx.AsyncClient` methods |
| ChromaDB | Ephemeral in-memory collections per test |
| Orchestrator | `patch.object(orchestrator, "invoke")` with `AsyncMock` for endpoint tests |

---

## Shared Hypothesis Strategies (`tests/conftest.py`)

### Primitive Strategies

| Strategy | Description |
|----------|-------------|
| `safe_text` | Unicode text (letters, numbers, punctuation, spaces), 1-100 chars |
| `safe_id` | Alphanumeric text, 1-30 chars |
| `safe_url` | URLs matching `https://example.com/[a-z0-9]{1,20}` |
| `datetimes` | UTC datetimes between 2020-01-01 and 2030-12-31 |
| `source_types` | Sampled from `SourceType` enum |
| `insight_types` | Sampled from `InsightType` enum |
| `alert_statuses` | Sampled from `AlertStatus` enum |
| `priorities` | One of: low, medium, high, critical |
| `pr_states` | One of: open, closed, merged |
| `ticket_statuses` | One of: open, in_progress, done, blocked |

### Composite Strategies (generate full model dicts)

`activity_entries()`, `activity_summaries()`, `action_items()`, `meeting_intelligences()`, `standup_reports()`, `insight_alerts()`, `commits()`, `pull_requests()`, `tickets()`, `meetings()`, `context_docs()`

---

## Unit Test Coverage Details

### Authentication (`test_auth.py`)
- Login with valid/invalid credentials, empty username, short password
- Access token creation and decoding (correct sub, roles, future exp)
- `get_current_user` with valid/invalid/expired/wrong-secret tokens
- Refresh token flow: valid refresh, expired refresh, access token used as refresh

### Security (`test_security.py`)
- Audit logger: event recording, correct fields, chronological ordering, invalid event type rejection
- Rate limiting: limiter instance, default value, app attachment, exception handler
- CORS: default origin, middleware addition, preflight allow/deny
- Size limits: 1MB default, 50MB upload, middleware attachment

### Content Filter (`test_content_filter.py`)
- All 8 injection patterns detected (16 test cases with variations)
- All 3 abuse patterns detected (7 test cases)
- 5 clean inputs pass through
- `sanitize()`: HTML stripping, null byte removal, whitespace collapsing

### MCP Servers (`test_mcp_servers.py`)
- Base class: auth with no/empty/valid credentials, retry on ConnectionError/TimeoutError, no retry on non-transient, success on second attempt
- Git: commits, PRs, diffs, dispatch routing, unauthenticated access (4 methods × 2 states)
- Jira: create/update tickets, assigned tasks, dispatch, unauthenticated
- Slack: post message, DM, channel messages, unauthenticated
- Calendar: meetings, transcripts (known/unknown ID), unauthenticated

### Context Engine (`test_context_engine.py`)
- Store returns doc ID, round-trip content/source_type preservation
- Metadata: source_type, timestamp, related_users, related_tickets preserved
- Filtered retrieval: by source_type, date_range, user, combined filters
- Result limits: capped at 5, respects lower limits
- Similarity ranking: descending order, positive scores
- Unavailability: init/store/query failures raise 503
- Empty collection returns empty results

### Gemini (`test_gemini_guardrails.py`, `test_gemini_stt.py`)
- Safety settings: 4 categories, all BLOCK_MEDIUM_AND_ABOVE
- System prompt: contains work/engineering constraints
- Client creation with API key
- generate/summarize/extract call through to `client.aio.models.generate_content`
- STT format validation: 3 accepted extensions × 3 cases (lower/upper/mixed) + paths, 6 rejected extensions, no extension, empty, dot-only
- Transcription: success returns TranscriptionResult, upload/generate failures propagate

### Agents (`test_activity_agent.py`, `test_meeting_agent.py`, `test_standup_agent.py`, `test_insight_agent.py`)
- Activity: collection from all servers, updated state, no MCP → empty entries, individual MCP failures → warnings, valid source types/timestamps, ChromaDB storage
- Meeting: action item extraction, decisions, participants, summary, markdown code fence handling, Gemini failure, no Gemini client, short/empty transcript rejection, Jira gating (owner+description required, missing owner/description/empty string, Jira failure, no Jira MCP), ChromaDB storage
- Standup: done/closed/resolved tickets → yesterday, merged PRs → yesterday, open/in-progress → today, action items → today, blocked tickets/status → blockers, stale PRs → blockers, empty data → empty sections, state propagation
- Insight: stale PR detection (3 days old = stale, 1 day = not), closed PR not flagged, multiple stale PRs, blocked ticket detection, alert fields (type, ID, status, affected items, suggested action), no alerts when no issues, Slack called per alert, Slack message content, Slack failure doesn't crash, no Slack when no alerts, state handling, MCP failures

### API Endpoints (`test_api_endpoints.py`)
- Health check, login (valid/invalid), refresh (valid/invalid)
- Activity summary (unauth/auth), standup (unauth/auth)
- Meetings upload (unauth, invalid format, valid format), process (unauth, short transcript, valid)
- Chat (unauth, valid question, content filter rejection)
- Insights (unauth/auth), settings GET/PUT, audit logging on settings change

---

## Property-Based Test Coverage

All property tests use `@settings(max_examples=10, deadline=None)`.

### Security Properties (`test_security_props.py` — 12 tests)
- Rate limited endpoint returns 429 after exceeding limit
- Malformed login (missing fields) rejected
- Short transcript rejected at endpoint
- Protected endpoints require auth (all 7 protected paths)
- Invalid JWT token rejected
- API key never appears in any API response body
- Injection patterns rejected by content filter
- Injection patterns rejected at chat endpoint
- Login attempt is audit logged
- Settings change is audit logged
- Abuse patterns rejected by filter and at endpoint

### MCP Properties (`test_mcp_props.py` — 4 tests)
- Auth error message contains service name
- `call()` unauthenticated error contains service name
- Transient error retries exactly once then fails
- Transient error retry succeeds on second attempt

### Context Engine Properties (`test_context_engine_props.py` — 7 tests)
- Stored document is always retrievable
- Metadata survives round-trip
- Results sorted by similarity descending and capped
- Query with filters capped at 5
- Source type filter compliance
- Date range filter compliance
- User filter compliance

### Activity Agent Properties (`test_activity_agent_props.py` — 2 tests)
- All entries have valid source type and non-null timestamp
- Warnings match unreachable MCP servers

### Meeting Agent Properties (`test_meeting_agent_props.py` — 3 tests)
- Valid transcript produces structured intelligence with all required fields
- Jira gating respects owner and description presence
- Short transcript returns error, no intelligence

### Standup Agent Properties (`test_standup_agent_props.py` — 1 test)
- Section placement correctness (blocked → blockers, done → yesterday, open → today)

### Insight Agent Properties (`test_insight_agent_props.py` — 2 tests)
- Stale PRs and blocked tickets flagged correctly based on thresholds
- Slack invoked exactly once per alert

### Orchestrator Properties (`test_orchestrator_props.py` — 5 tests)
- Standup executes activity agent first
- Route map determines correct agent sequence
- Session maintains context across questions
- Different sessions are isolated
- Activity failure still returns errors, standup still runs, error entry produced

### API Properties (`test_api_props.py` — 8 tests)
- Supported audio formats accepted, unsupported rejected, no extension rejected
- validate_format returns True iff extension is supported
- Chat includes sources when context available
- No-context query returns empty sources and appropriate message
