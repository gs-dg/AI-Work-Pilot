"""Insight alert data models."""

from datetime import datetime

from pydantic import BaseModel

from backend.models.enums import AlertStatus, InsightType


class InsightAlert(BaseModel):
    id: str
    type: InsightType
    title: str
    description: str
    affected_items: list[str]
    suggested_action: str
    status: AlertStatus = AlertStatus.ACTIVE
    created_at: datetime
