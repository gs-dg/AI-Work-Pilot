"""Standup report data models."""

from datetime import datetime

from pydantic import BaseModel


class StandupReport(BaseModel):
    user_id: str
    date: datetime
    yesterday: list[str]
    today: list[str]
    blockers: list[str]
