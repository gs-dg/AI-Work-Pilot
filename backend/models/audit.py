"""Audit logging data models."""

from datetime import datetime

from pydantic import BaseModel

from backend.models.enums import AuditEventType


class AuditEntry(BaseModel):
    event_type: AuditEventType
    user_id: str
    timestamp: datetime
    details: dict = {}
    ip_address: str | None = None
