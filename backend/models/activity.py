"""Activity tracking data models."""

from datetime import datetime

from pydantic import BaseModel

from backend.models.enums import SourceType


class ActivityEntry(BaseModel):
    source: SourceType
    title: str
    description: str
    timestamp: datetime
    url: str | None = None
    metadata: dict = {}


class ActivitySummary(BaseModel):
    user_id: str
    date: datetime
    entries: list[ActivityEntry]
    warnings: list[str] = []  # MCP unavailability warnings
