"""Pydantic data models for the AI Work Copilot."""

from backend.models.enums import (
    AlertStatus,
    AuditEventType,
    InsightType,
    SourceType,
)
from backend.models.auth import (
    AuthenticatedUser,
    LoginRequest,
    RefreshRequest,
    TokenResponse,
)
from backend.models.activity import ActivityEntry, ActivitySummary
from backend.models.meeting import (
    ActionItem,
    MeetingIntelligence,
    TranscriptRequest,
    TranscriptionResult,
)
from backend.models.standup import StandupReport
from backend.models.insights import InsightAlert
from backend.models.context import ContextDoc
from backend.models.chat import ChatRequest, ChatResponse
from backend.models.settings import MCPCredentials, Settings
from backend.models.audit import AuditEntry
from backend.models.mcp import Commit, Meeting, Message, PR, Ticket, TicketCreate

__all__ = [
    # Enums
    "SourceType",
    "InsightType",
    "AlertStatus",
    "AuditEventType",
    # Auth
    "LoginRequest",
    "TokenResponse",
    "RefreshRequest",
    "AuthenticatedUser",
    # Activity
    "ActivityEntry",
    "ActivitySummary",
    # Meeting
    "ActionItem",
    "MeetingIntelligence",
    "TranscriptRequest",
    "TranscriptionResult",
    # Standup
    "StandupReport",
    # Insights
    "InsightAlert",
    # Context
    "ContextDoc",
    # Chat
    "ChatRequest",
    "ChatResponse",
    # Settings
    "MCPCredentials",
    "Settings",
    # Audit
    "AuditEntry",
    # MCP primitives
    "Commit",
    "PR",
    "Ticket",
    "TicketCreate",
    "Meeting",
    "Message",
]
