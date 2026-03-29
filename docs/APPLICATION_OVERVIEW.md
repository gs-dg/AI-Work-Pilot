# AI Work Copilot — Application Overview

## 1. Introduction

AI Work Copilot is a production-grade, multi-agent personal engineering assistant that consolidates a developer's daily workflow into a single intelligent dashboard. It connects to the tools engineers already use — GitHub, Jira, Slack, and Google Calendar — and uses Google Gemini 2.0 Flash to synthesize, summarize, and surface actionable insights across all of them.

The core value proposition: eliminate the 30–45 minutes engineers spend each morning context-switching between tools to reconstruct what happened, what needs attention, and what to report at standup.

---

## 2. Problem Statement

Software engineers lose significant productivity daily to:

- **Context switching** — Jumping between GitHub, Jira, Slack, Calendar, and email to piece together what happened and what needs attention
- **Meeting overhead** — Attending meetings, then manually writing up action items and decisions afterward
- **Standup preparation** — Spending 10–15 minutes every morning reconstructing yesterday's work
- **Blind spots** — Missing stale PRs that need review, blocked tickets that need escalation, or repeated bugs in the same component
- **Knowledge silos** — Work context scattered across tools with no unified search or retrieval

---

## 3. Architecture

### 3.1 High-Level System Diagram

```
  Developer's Tools          MCP Servers              AI Agents              User Interface
  ┌──────────┐          ┌──────────────┐        ┌─────────────────┐      ┌──────────────┐
  │  GitHub  │◄────────►│   Git MCP    │◄──────►│ Activity Agent  │─────►│  Dashboard   │
  ├──────────┤          ├──────────────┤        ├─────────────────┤      ├──────────────┤
  │   Jira   │◄────────►│  Jira MCP    │◄──────►│ Meeting Agent   │─────►│  Meetings    │
  ├──────────┤          ├──────────────┤        ├─────────────────┤      ├──────────────┤
  │  Slack   │◄────────►│  Slack MCP   │◄──────►│ Standup Agent   │─────►│   Chat       │
  ├──────────┤          ├──────────────┤        ├─────────────────┤      ├──────────────┤
  │ Calendar │◄────────►│Calendar MCP  │◄──────►│ Insight Agent   │─────►│  Settings    │
  └──────────┘          └──────────────┘        └────────┬────────┘      └──────────────┘
                                                         │
                                                ┌────────▼────────┐
                                                │  Google Gemini   │
                                                │  2.0 Flash LLM   │
                                                ├─────────────────┤
                                                │  ChromaDB        │
                                                │  Vector Memory   │
                                                └─────────────────┘
```

### 3.2 Technology Stack

| Layer | Technology |
|-------|-----------|
| Backend Framework | FastAPI (Python, async) |
| LLM | Google Gemini 2.0 Flash via `google-genai` SDK |
| Agent Orchestration | LangGraph StateGraph |
| Vector Database | ChromaDB (embedded, SQLite-backed) |
| HTTP Client | httpx (async, proxy-aware) |
| Authentication | PyJWT (HS256) |
| Rate Limiting | slowapi |
| Frontend | React 19 + TypeScript 5.8 + Vite 6 |
| Routing | React Router 7 |

### 3.3 Request Lifecycle

```
HTTP Request → CORS → Size Limit → Rate Limit → JWT Auth → Content Filter (chat)
  → Orchestrator → Agent(s) → MCP Servers (real HTTP) → Gemini LLM → ChromaDB
  → Response Filter → Audit Log → JSON Response
```

For detailed backend implementation, see [BACKEND.md](BACKEND.md).
For detailed frontend implementation, see [FRONTEND.md](FRONTEND.md).
For API endpoint reference, see [API_REFERENCE.md](API_REFERENCE.md).

---

## 4. Key Features

### 4.1 Activity Dashboard
Aggregates recent commits, open PRs, assigned tickets, and upcoming meetings from Git, Jira, and Calendar into a unified view. Each entry is tagged by source type and timestamp. Data is stored in ChromaDB for future chat retrieval.

### 4.2 Auto-Generated Standup Reports
One-click standup generation that classifies all work data into Yesterday/Today/Blockers using rule-based logic. Output is editable in the UI with copy-to-clipboard for pasting into Slack.

### 4.3 Meeting Intelligence Pipeline
Transforms meeting recordings (WAV/MP3/M4A, up to 50MB) or pasted transcripts into structured data: summary, action items with owners, key decisions, and participant list. Action items with identified owners are automatically created as Jira tickets.

### 4.4 Proactive Insight Detection
Continuously scans for stale PRs (>2 days without update), blocked tickets, and repeated bug patterns. Sends automated Slack notifications for each finding with suggested actions.

### 4.5 Context-Aware Chat (RAG)
Natural language Q&A grounded in the developer's actual work data using Retrieval-Augmented Generation. Queries ChromaDB for semantically relevant documents, injects them into the Gemini prompt alongside conversation history, and returns answers with source attribution and similarity scores.

### 4.6 Credential Management with Real-Time Validation
Settings page for configuring API credentials for all 4 services. On save, credentials are validated concurrently against real API endpoints. Per-service status indicators show Connected/Failed with specific error messages.

---

## 5. Security Architecture

The application implements defense-in-depth with 9 security layers:

| # | Layer | Implementation |
|---|-------|---------------|
| 1 | CORS | Restricts origins to configured frontend domain |
| 2 | Request Size Limiting | 1MB for API calls, 50MB for file uploads |
| 3 | Rate Limiting | Per-IP limits (10/min auth, 5/min uploads, 60/min default) |
| 4 | JWT Authentication | HS256 tokens with 1-hour access + 7-day refresh |
| 5 | Content Filter | Blocks prompt injection (8 patterns) and abusive language (3 patterns) |
| 6 | Response Filter | Blocks unsafe Gemini responses (MEDIUM/HIGH safety ratings) |
| 7 | Audit Logging | Records auth attempts, settings changes with timestamps and IPs |
| 8 | Gemini Safety Settings | BLOCK_MEDIUM_AND_ABOVE on all 4 harm categories |
| 9 | Work-Scoped System Prompt | LLM restricted to engineering/work topics only |

For detailed security implementation, see [BACKEND.md](BACKEND.md).

---

## 6. Process Flows

### Flow 1: Daily Dashboard Load

```
User opens Dashboard → Frontend fires 3 parallel API calls:
  POST /api/activity/summary  → Orchestrator → Activity Agent
  POST /api/standup/generate  → Orchestrator → Activity Agent → Standup Agent
  GET  /api/insights/alerts   → Orchestrator → Insight Agent

Each agent queries its MCP servers via real HTTP calls:
  Activity Agent → Git MCP (commits, PRs) + Jira MCP (tickets) + Calendar MCP (meetings)
  Standup Agent  → Reads activity_summary from shared state → classifies items
  Insight Agent  → Git MCP (stale PRs) + Jira MCP (blocked tickets) → Slack alerts

Results returned → Dashboard renders 3 cards with live data
```

### Flow 2: Meeting Intelligence

```
User uploads audio OR pastes transcript
  → Audio: Gemini STT transcribes (WAV/MP3/M4A, <50MB)
  → Meeting Agent validates (≥10 words)
  → Gemini extracts: summary, action_items, decisions, participants
  → Action items with owner+description → auto-create Jira tickets
  → Store in ChromaDB → Display structured results
```

### Flow 3: Context-Aware Chat

```
User asks question
  → Content Filter checks for injection/abuse
  → ChromaDB queried for top-5 relevant documents
  → Prompt built: conversation history + context + question
  → Gemini generates grounded answer
  → Response returned with source documents + similarity scores
  → Session history maintained for multi-turn conversation
```

---

## 7. Environment Configuration

All configuration is managed via `.env` file, loaded at startup using `python-dotenv`:

| Variable | Purpose | Default |
|----------|---------|---------|
| `GEMINI_API_KEY` | Google Gemini 2.0 Flash API key | (required) |
| `JWT_SECRET` | Secret key for HS256 JWT signing | `dev-secret-key-change-in-production` |
| `CORS_ORIGIN` | Allowed frontend origin | `http://localhost:5173` |
| `RATE_LIMIT_DEFAULT` | Default rate limit | `60/minute` |
| `MAX_UPLOAD_SIZE_MB` | Maximum file upload size | `50` |
| `CHROMADB_PATH` | ChromaDB storage path | `./data/chromadb` |
| `HTTPS_PROXY` | Corporate proxy URL for outbound HTTP | (optional) |

---

## 8. Project Metrics

| Metric | Value |
|--------|-------|
| Backend Python modules | 28 |
| Frontend TypeScript modules | 10 |
| Pydantic data models | 22 |
| API endpoints | 11 |
| AI agents | 4 |
| MCP servers | 4 (real HTTP integrations) |
| Security layers | 9 |
| Unit tests | 288 |
| Property-based tests | 44 |
| Total automated tests | 332 |

For testing details, see [TESTING.md](TESTING.md).

---

## 9. Key Differentiators

1. **Multi-agent architecture** — Four specialized agents with dependency ordering, fault isolation, and shared state via LangGraph (not a monolithic chatbot).
2. **Real API integrations** — Production-grade HTTP calls to GitHub, Jira, Slack, and Google Calendar via `httpx.AsyncClient` with retry logic, error classification, and proxy support.
3. **Vector memory (RAG)** — All work context stored as embeddings in ChromaDB. Chat answers are grounded in real data with source attribution.
4. **Automatic Jira ticket creation** — Meeting action items with identified owners are auto-created as Jira tickets.
5. **Proactive insight detection** — Actively scans for stale PRs and blocked tickets, sends Slack alerts without user prompting.
6. **9-layer security** — Defense-in-depth from CORS to work-scoped LLM guardrails.
7. **Property-based testing** — 44 Hypothesis tests verify formal correctness invariants across randomly generated inputs.
8. **Graceful degradation** — Every MCP failure is caught independently; partial results are always returned.
9. **Modern SDK** — Uses the new `google-genai` unified SDK with proper async support via `client.aio.models.generate_content()`.

---

## 10. Quick Start

```bash
# Configure
cp .env.example .env   # Set GEMINI_API_KEY, optionally HTTPS_PROXY

# Backend
pip install -r requirements.txt
python -m uvicorn backend.main:app --reload --port 8000

# Frontend (separate terminal)
cd frontend && npm install && npm run dev
```

Open http://localhost:5173 → Login with `DgUser` / `user1234`

---

## 11. Documentation Index

| Document | Content |
|----------|---------|
| [APPLICATION_OVERVIEW.md](APPLICATION_OVERVIEW.md) | This file — architecture, features, flows, metrics |
| [APPLICATION_SPEC.md](APPLICATION_SPEC.md) | High-level application specification (proposal format) |
| [BACKEND.md](BACKEND.md) | Backend implementation: modules, agents, MCP servers, orchestrator, models, security |
| [FRONTEND.md](FRONTEND.md) | Frontend implementation: pages, components, auth flow, design system |
| [API_REFERENCE.md](API_REFERENCE.md) | Complete API endpoint reference with request/response examples |
| [TESTING.md](TESTING.md) | Test strategy, structure, shared strategies, coverage details |
| [README.md](README.md) | Project README |
