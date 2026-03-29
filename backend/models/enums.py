"""Shared enumerations for the AI Work Copilot."""

from enum import Enum


class SourceType(str, Enum):
    COMMIT = "commit"
    PR = "pull_request"
    TICKET = "ticket"
    MEETING = "meeting"
    SLACK = "slack"


class InsightType(str, Enum):
    STALE_PR = "stale_pr"
    BLOCKED_TICKET = "blocked_ticket"
    REPEATED_BUGS = "repeated_bugs"


class AlertStatus(str, Enum):
    ACTIVE = "active"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED = "resolved"


class AuditEventType(str, Enum):
    AUTH_ATTEMPT = "auth_attempt"
    AUTH_SUCCESS = "auth_success"
    AUTH_FAILURE = "auth_failure"
    SETTINGS_CHANGE = "settings_change"
    CREDENTIAL_UPDATE = "credential_update"
    RATE_LIMIT_EXCEEDED = "rate_limit_exceeded"
