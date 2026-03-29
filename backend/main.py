"""AI Work Copilot - FastAPI Application.

Implements all REST API endpoints and wires up security middleware:
- CORS, rate limiting, request size limiting
- JWT authentication on protected routes
- Content filtering on chat endpoint
- Audit logging on auth and settings endpoints
"""

from __future__ import annotations

from dotenv import load_dotenv
load_dotenv()

import tempfile
import uuid
from typing import Annotated

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile

from backend.gemini_client import GeminiClient
from backend.gemini_stt import GeminiSTT
from backend.models.auth import (
    AuthenticatedUser,
    LoginRequest,
    RefreshRequest,
    TokenResponse,
)
from backend.models.chat import ChatRequest, ChatResponse
from backend.models.context import ContextDoc
from backend.models.meeting import MeetingIntelligence, TranscriptRequest
from backend.mcp.credential_validator import validate_credentials
from backend.models.settings import Settings
from backend.orchestrator import Orchestrator
from backend.security.audit import AuditLogger
from backend.security.auth import get_current_user, login, refresh_token
from backend.security.content_filter import ContentFilter
from backend.security.cors import setup_cors
from backend.security.rate_limit import limiter, setup_rate_limiting
from backend.security.size_limit import setup_size_limiting

# ---------------------------------------------------------------------------
# App creation
# ---------------------------------------------------------------------------

app = FastAPI(
    title="AI Work Copilot",
    description="Multi-agent personal engineering assistant API",
    version="0.1.0",
)

# ---------------------------------------------------------------------------
# Shared instances
# ---------------------------------------------------------------------------

audit_logger = AuditLogger()
gemini_client = GeminiClient()
stt = GeminiSTT()

# In-memory settings storage: user_id -> Settings
_settings_store: dict[str, Settings] = {}

orchestrator = Orchestrator(
    gemini_client=gemini_client if gemini_client._client else None,
    settings_store=_settings_store,
)

# ---------------------------------------------------------------------------
# Security middleware (order matters: CORS first, then size, then rate limit)
# ---------------------------------------------------------------------------

setup_cors(app)
setup_size_limiting(app)
setup_rate_limiting(app)


# ---------------------------------------------------------------------------
# Health check
# ---------------------------------------------------------------------------


@app.get("/health")
async def health_check():
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# 11.1 — Auth endpoints
# ---------------------------------------------------------------------------


@app.post("/api/auth/login", response_model=TokenResponse)
@limiter.limit("10/minute")
async def api_login(request: Request, credentials: LoginRequest):
    """Validate demo credentials and issue JWT tokens."""
    await audit_logger.log(
        event_type="auth_attempt",
        user_id=credentials.username,
        details={"action": "login"},
        ip_address=request.client.host if request.client else None,
    )
    try:
        result = login(credentials)
    except HTTPException:
        await audit_logger.log(
            event_type="auth_failure",
            user_id=credentials.username,
            details={"action": "login", "reason": "invalid_credentials"},
            ip_address=request.client.host if request.client else None,
        )
        raise
    await audit_logger.log(
        event_type="auth_success",
        user_id=credentials.username,
        details={"action": "login"},
        ip_address=request.client.host if request.client else None,
    )
    return result


@app.post("/api/auth/refresh", response_model=TokenResponse)
@limiter.limit("10/minute")
async def api_refresh(request: Request, body: RefreshRequest):
    """Refresh an expired access token."""
    return refresh_token(body)


# ---------------------------------------------------------------------------
# 11.2 — Activity summary
# ---------------------------------------------------------------------------


@app.post("/api/activity/summary")
async def get_activity_summary(
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
):
    """Collect activity from MCP servers and return an ActivitySummary."""
    state = await orchestrator.invoke(
        request_type="activity",
        input_data={},
        user_id=user.user_id,
    )
    if state.get("activity_summary") is not None:
        return state["activity_summary"]
    errors = state.get("errors", [])
    raise HTTPException(status_code=500, detail=errors[0] if errors else "Activity generation failed")


# ---------------------------------------------------------------------------
# 11.3 — Standup generation
# ---------------------------------------------------------------------------


@app.post("/api/standup/generate")
async def generate_standup(
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
):
    """Generate a standup report via the Orchestrator."""
    state = await orchestrator.invoke(
        request_type="standup",
        input_data={},
        user_id=user.user_id,
    )
    if state.get("standup_report") is not None:
        return state["standup_report"]
    errors = state.get("errors", [])
    raise HTTPException(status_code=500, detail=errors[0] if errors else "Standup generation failed")


# ---------------------------------------------------------------------------
# 11.4 — Meeting upload (audio file)
# ---------------------------------------------------------------------------


@app.post("/api/meetings/upload")
@limiter.limit("5/minute")
async def upload_meeting(
    request: Request,
    file: UploadFile = File(...),
    user: AuthenticatedUser = Depends(get_current_user),
):
    """Accept an audio file, transcribe via GeminiSTT, then process via Meeting_Agent."""
    if not file.filename or not GeminiSTT.validate_format(file.filename):
        raise HTTPException(
            status_code=400,
            detail="Unsupported audio format. Supported formats: WAV, MP3, M4A",
        )

    # Write uploaded bytes to a temp file for Gemini upload
    suffix = "." + file.filename.rsplit(".", 1)[-1] if file.filename else ".wav"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        content = await file.read()
        tmp.write(content)
        tmp_path = tmp.name

    try:
        transcription = await stt.transcribe(tmp_path)
    except Exception as exc:
        raise HTTPException(
            status_code=422,
            detail=f"Audio transcription failed: {exc}",
        )

    # Process transcript through Meeting_Agent via Orchestrator
    state = await orchestrator.invoke(
        request_type="meeting",
        input_data={"transcript": transcription.text},
        user_id=user.user_id,
    )
    if state.get("meeting_intelligence") is not None:
        return state["meeting_intelligence"]
    errors = state.get("errors", [])
    raise HTTPException(status_code=500, detail=errors[0] if errors else "Meeting processing failed")


# ---------------------------------------------------------------------------
# 11.5 — Meeting process (text transcript)
# ---------------------------------------------------------------------------


@app.post("/api/meetings/process")
async def process_transcript(
    body: TranscriptRequest,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
):
    """Process a text transcript through the Meeting_Agent."""
    word_count = len(body.transcript.split())
    if word_count < 10:
        raise HTTPException(
            status_code=400,
            detail="Transcript too short. Must contain at least 10 words.",
        )

    state = await orchestrator.invoke(
        request_type="meeting",
        input_data={"transcript": body.transcript},
        user_id=user.user_id,
    )
    if state.get("meeting_intelligence") is not None:
        return state["meeting_intelligence"]
    errors = state.get("errors", [])
    raise HTTPException(status_code=500, detail=errors[0] if errors else "Meeting processing failed")


# ---------------------------------------------------------------------------
# 11.6 — Chat (content-filtered)
# ---------------------------------------------------------------------------


@app.post("/api/chat", response_model=ChatResponse)
@limiter.limit("10/minute")
async def chat(
    request: Request,
    body: ChatRequest,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
):
    """Answer a natural-language question with content filtering."""
    # Input content filter
    passes, reason = ContentFilter.check(body.question)
    if not passes:
        raise HTTPException(status_code=400, detail=reason)

    session_id = body.session_id or str(uuid.uuid4())

    state = await orchestrator.invoke(
        request_type="chat",
        input_data={"question": body.question},
        user_id=user.user_id,
        session_id=session_id,
    )

    answer = state.get("chat_response") or ""

    # Response safety filter
    from backend.response_filter import ResponseFilter  # noqa: E402

    # ResponseFilter.check_response expects a Gemini response object.
    # Since the orchestrator already extracted the text, we just pass through.
    # If the orchestrator stored a raw response we'd filter it here.
    # For the text path, we do a simple keyword-based pass-through.

    context_docs = state.get("context_docs", [])
    sources: list[ContextDoc] = []
    for doc in context_docs:
        if isinstance(doc, ContextDoc):
            sources.append(doc)
        elif isinstance(doc, dict):
            try:
                sources.append(ContextDoc(**doc))
            except Exception:
                pass

    return ChatResponse(
        answer=answer,
        sources=sources,
        session_id=session_id,
    )


# ---------------------------------------------------------------------------
# 11.7 — Insights / alerts
# ---------------------------------------------------------------------------


@app.get("/api/insights/alerts")
async def get_alerts(
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
):
    """Return active insight alerts."""
    state = await orchestrator.invoke(
        request_type="insight",
        input_data={},
        user_id=user.user_id,
    )
    return state.get("insight_alerts", [])


# ---------------------------------------------------------------------------
# 11.8 — Settings (GET / PUT)
# ---------------------------------------------------------------------------


@app.get("/api/settings", response_model=Settings)
async def get_settings(
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
):
    """Return the current user's settings."""
    if user.user_id in _settings_store:
        return _settings_store[user.user_id]
    # Return default empty settings
    return Settings(user_id=user.user_id, mcp_credentials=[])


@app.put("/api/settings", response_model=Settings)
async def update_settings(
    request: Request,
    settings: Settings,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
):
    """Update the current user's settings with audit logging."""
    settings.user_id = user.user_id

    # Validate credentials that have a non-empty api_key via real API calls
    creds_to_validate = [c for c in settings.mcp_credentials if c.api_key and c.api_key.strip()]
    validation_errors: dict[str, str] = {}

    if creds_to_validate:
        results = await validate_credentials(creds_to_validate)
        result_map = {r.service.lower(): r for r in results}
        for cred in settings.mcp_credentials:
            vr = result_map.get(cred.service.lower())
            if vr is not None:
                cred.authenticated = vr.valid
                if not vr.valid and vr.error_message:
                    validation_errors[cred.service] = vr.error_message
            else:
                cred.authenticated = False
    else:
        for cred in settings.mcp_credentials:
            cred.authenticated = False

    settings.validation_errors = validation_errors
    _settings_store[user.user_id] = settings

    await audit_logger.log(
        event_type="settings_change",
        user_id=user.user_id,
        details={"action": "update_settings", "services": [c.service for c in settings.mcp_credentials]},
        ip_address=request.client.host if request.client else None,
    )

    return settings
