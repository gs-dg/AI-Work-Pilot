"""Meeting intelligence data models."""

from datetime import datetime

from pydantic import BaseModel, constr


class ActionItem(BaseModel):
    description: str
    owner: str | None = None
    deadline: datetime | None = None
    jira_ticket_id: str | None = None


class MeetingIntelligence(BaseModel):
    transcript_id: str
    summary: str
    action_items: list[ActionItem]
    decisions: list[str]
    participants: list[str] = []
    meeting_date: datetime | None = None


class TranscriptRequest(BaseModel):
    transcript: constr(min_length=1, max_length=100000)


class TranscriptionResult(BaseModel):
    text: str
    language: str
    duration_seconds: float
