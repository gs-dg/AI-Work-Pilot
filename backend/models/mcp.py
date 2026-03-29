"""MCP server primitive data models."""

from datetime import datetime

from pydantic import BaseModel


class Commit(BaseModel):
    sha: str
    message: str
    author: str
    timestamp: datetime
    files_changed: list[str] = []


class PR(BaseModel):
    id: str
    title: str
    author: str
    state: str
    created_at: datetime
    updated_at: datetime
    reviewers: list[str] = []


class Ticket(BaseModel):
    id: str
    title: str
    status: str
    assignee: str | None = None
    priority: str = "medium"
    labels: list[str] = []
    blocked: bool = False


class TicketCreate(BaseModel):
    title: str
    description: str
    assignee: str | None = None
    priority: str = "medium"


class Meeting(BaseModel):
    id: str
    title: str
    start_time: datetime
    end_time: datetime
    participants: list[str] = []


class Message(BaseModel):
    id: str
    channel: str
    author: str
    text: str
    timestamp: datetime
