"""Context engine data models."""

from datetime import datetime

from pydantic import BaseModel

from backend.models.enums import SourceType


class ContextDoc(BaseModel):
    id: str
    content: str
    source_type: SourceType
    timestamp: datetime
    related_users: list[str] = []
    related_tickets: list[str] = []
    similarity_score: float = 0.0
