"""Chat data models."""

from pydantic import BaseModel, constr

from backend.models.context import ContextDoc


class ChatRequest(BaseModel):
    question: constr(min_length=1, max_length=2000)
    session_id: str | None = None


class ChatResponse(BaseModel):
    answer: str
    sources: list[ContextDoc] = []
    session_id: str
