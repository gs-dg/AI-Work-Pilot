# AI Work Copilot

A multi-agent personal engineering assistant that aggregates data from Git, Jira, Slack, and Calendar via MCP (Model Context Protocol) servers, processes it through specialized AI agents powered by Google Gemini 2.0 Flash, and delivers actionable insights through a React dashboard.

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                        React Frontend (Vite)                    │
│  Login │ Dashboard │ Meetings │ Chat │ Settings                 │
│         AuthContext (in-memory JWT) · React Router v7           │
└──────────────────────────┬──────────────────────────────────────┘
                           │  /api/* (Vite proxy → :8000)
┌──────────────────────────▼──────────────────────────────────────┐
│                     FastAPI Backend (:8000)                     │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │ Security Middleware Stack (applied in order)             │   │
│  │  1. CORS (allow localhost:5173)                          │   │
│  │  2. Request Size Limit (1MB default / 50MB uploads)      │   │
│  │  3. Rate Limiting (slowapi, 60/min default)              │   │
│  └──────────────────────────────────────────────────────────┘   │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │ JWT Auth · Content Filter · Audit Logger                 │   │
│  └──────────────────────────────────────────────────────────┘   │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │ Agent Orchestrator (LangGraph StateGraph)                │   │
│  │  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌───────────┐    │   │
│  │  │ Activity │ │ Meeting  │ │ Standup  │ │  Insight  │    │   │
│  │  │  Agent   │ │  Agent   │ │  Agent   │ │   Agent   │    │   │
│  │  └────┬─────┘ └────┬─────┘ └────┬─────┘ └─────┬─────┘    │   │
│  └───────┼────────────┼────────────┼──────────────┼─────────┘   │
│  ┌───────▼────────────▼────────────▼──────────────▼─────────┐   │
│  │ MCP Servers: Git │ Jira │ Slack │ Calendar (mock data)   │   │
│  └──────────────────────────────────────────────────────────┘   │
│  ┌──────────────────┐  ┌────────────────────────────────────┐   │
│  │ Gemini Client    │  │ Context Engine (ChromaDB vectors)  │   │
│  │ (2.0 Flash)      │  │                                    │   │
│  └──────────────────┘  └────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────┘
```

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Frontend | React 19, React Router 7, TypeScript 5.8, Vite 6 |
| Backend | Python 3.13, FastAPI, Pydantic v2 |
| AI/LLM | Google Gemini 2.0 Flash (`google-genai`) |
| Orchestration | LangGraph (`langgraph`) StateGraph |
| Vector DB | ChromaDB (embedded, in-memory or persistent) |
| Auth | PyJWT (HS256, simulated demo credentials) |
| Rate Limiting | slowapi |
| Testing | pytest, Hypothesis (property-based testing) |

## Quick Start

### Prerequisites

- Python 3.11+
- Node.js 18+
- A Google Gemini API key (get one at https://aistudio.google.com/apikey)

### 1. Environment Setup

Copy `.env.example` to `.env` and fill in your Gemini API key:

```
GEMINI_API_KEY=your-actual-gemini-api-key
JWT_SECRET=dev-secret-key-change-in-production
CORS_ORIGIN=http://localhost:5173
RATE_LIMIT_DEFAULT=60/minute
MAX_UPLOAD_SIZE_MB=50
CHROMADB_PATH=./data/chromadb
```

### 2. Install Python Dependencies

```bash
pip install -r requirements.txt
```

### 3. Install Frontend Dependencies

```bash
cd frontend
npm install
```

### 4. Run the Application

Start the backend (from project root):
```bash
python -m uvicorn backend.main:app --reload --port 8000
```

Start the frontend (in a separate terminal):
```bash
cd frontend
npm run dev
```

Open http://localhost:5173 in your browser.

### 5. Demo Credentials

| Field | Value |
|-------|-------|
| Username | `DgUser` |
| Password | `user1234` |

These are hardcoded demo credentials — there is no user database or signup flow.

## Running Tests

Unit tests (288 tests):
```bash
python -m pytest tests/unit/ -v --tb=short
```

Property-based tests (44 tests):
```bash
python -m pytest tests/property/ -v --tb=short
```

All tests:
```bash
python -m pytest tests/ -v --tb=short
```

TypeScript type check:
```bash
cd frontend
npx tsc --noEmit
```

Production build:
```bash
cd frontend
npm run build
```

## Project Structure

```
├── backend/
│   ├── main.py              # FastAPI app, all REST endpoints
│   ├── orchestrator.py       # LangGraph agent orchestrator
│   ├── context_engine.py     # ChromaDB vector storage/retrieval
│   ├── gemini_client.py      # Gemini 2.0 Flash API wrapper
│   ├── gemini_stt.py         # Gemini speech-to-text
│   ├── response_filter.py    # Response safety filter
│   ├── agents/
│   │   ├── activity_agent.py # Collects Git/Jira/Calendar activity
│   │   ├── meeting_agent.py  # Transcript → action items + decisions
│   │   ├── standup_agent.py  # Generates Yesterday/Today/Blockers
│   │   └── insight_agent.py  # Detects stale PRs, blocked tickets
│   ├── mcp/
│   │   ├── base.py           # Base MCP server (auth, retry)
│   │   ├── git_mcp.py        # Git commits, PRs, diffs (mock)
│   │   ├── jira_mcp.py       # Tickets, task assignment (mock)
│   │   ├── slack_mcp.py      # Messages, channels (mock)
│   │   └── calendar_mcp.py   # Meetings, transcripts (mock)
│   ├── models/               # 11 Pydantic model files
│   └── security/
│       ├── auth.py           # JWT auth (demo credentials)
│       ├── content_filter.py # Prompt injection detection
│       ├── cors.py           # CORS middleware
│       ├── rate_limit.py     # slowapi rate limiting
│       ├── size_limit.py     # Request body size limits
│       └── audit.py          # Audit event logging
├── frontend/
│   └── src/
│       ├── main.tsx          # React entry point
│       ├── App.tsx           # Route definitions
│       ├── api.ts            # HTTP client, token management
│       ├── context/AuthContext.tsx
│       ├── components/
│       │   ├── Layout.tsx    # Sidebar + main content
│       │   └── ProtectedRoute.tsx
│       └── pages/
│           ├── Login.tsx     # Glassmorphism login
│           ├── Dashboard.tsx # Activity, standup, alerts
│           ├── Meetings.tsx  # Audio upload + transcript
│           ├── Chat.tsx      # Context-aware chat
│           └── Settings.tsx  # MCP credential management
├── tests/
│   ├── conftest.py           # Hypothesis strategies
│   ├── unit/                 # 14 unit test files
│   └── property/             # 9 property test files
├── .env                      # Environment variables
└── .env.example              # Template
```

## Documentation Index

- [Backend Documentation](./docs/BACKEND.md) — API endpoints, agents, MCP servers, security, models
- [Frontend Documentation](./docs/FRONTEND.md) — React app, routing, pages, auth flow
- [Testing Documentation](./docs/TESTING.md) — Test structure, strategies, property tests
- [API Reference](./docs/API_REFERENCE.md) — All endpoints with request/response schemas
- [Application Overview](./docs/APPLICATION_OVERVIEW.md) — Detailed Application Overview
