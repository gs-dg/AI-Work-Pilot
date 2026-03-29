"""Unit tests for the Meeting Agent.

Covers:
- Extraction of action items and decisions from transcript
- Short transcript rejection (<10 words)
- Jira ticket creation gating (only when owner AND description non-empty)
- ChromaDB storage after generation
"""

import asyncio
import json
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.agents.meeting_agent import Meeting_Agent
from backend.models.meeting import ActionItem, MeetingIntelligence
from backend.models.mcp import Ticket


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_VALID_TRANSCRIPT = (
    "Alice said we should migrate the database to PostgreSQL by next Friday. "
    "Bob agreed and will handle the schema changes. Carol will update the CI pipeline. "
    "We decided to use blue-green deployment for the migration."
)

_GEMINI_RESPONSE_JSON = json.dumps({
    "summary": "Team discussed database migration to PostgreSQL.",
    "action_items": [
        {"description": "Handle schema changes", "owner": "Bob", "deadline": None},
        {"description": "Update CI pipeline", "owner": "Carol", "deadline": "2025-02-01T00:00:00"},
        {"description": "Review migration plan", "owner": None, "deadline": None},
    ],
    "decisions": ["Use blue-green deployment for migration"],
    "participants": ["Alice", "Bob", "Carol"],
})


def _make_gemini_client(response_text: str = _GEMINI_RESPONSE_JSON):
    """Create a mock GeminiClient that returns structured JSON."""
    client = AsyncMock()
    mock_response = MagicMock()
    mock_response.text = response_text
    client.generate = AsyncMock(return_value=mock_response)
    return client


def _make_jira_mcp():
    """Create a mock JiraMCP."""
    jira = AsyncMock()
    jira.create_ticket = AsyncMock(return_value=Ticket(
        id="WORK-9999",
        title="test",
        status="open",
        assignee="test",
        priority="medium",
    ))
    return jira


def _make_state(transcript: str = _VALID_TRANSCRIPT) -> dict:
    return {
        "user_id": "alice",
        "input_data": {"transcript": transcript},
        "errors": [],
    }


# ---------------------------------------------------------------------------
# Tests: Extraction of action items and decisions
# ---------------------------------------------------------------------------

class TestMeetingAgentExtraction:
    """Test extraction of action items and decisions from transcript."""

    def test_extracts_action_items(self):
        state = _make_state()
        result = asyncio.run(Meeting_Agent(state, gemini_client=_make_gemini_client()))
        intel = result["meeting_intelligence"]
        assert isinstance(intel, MeetingIntelligence)
        assert len(intel.action_items) == 3

    def test_action_items_have_descriptions(self):
        state = _make_state()
        result = asyncio.run(Meeting_Agent(state, gemini_client=_make_gemini_client()))
        intel = result["meeting_intelligence"]
        for item in intel.action_items:
            assert item.description

    def test_extracts_decisions(self):
        state = _make_state()
        result = asyncio.run(Meeting_Agent(state, gemini_client=_make_gemini_client()))
        intel = result["meeting_intelligence"]
        assert len(intel.decisions) >= 1
        assert "blue-green" in intel.decisions[0].lower()

    def test_extracts_participants(self):
        state = _make_state()
        result = asyncio.run(Meeting_Agent(state, gemini_client=_make_gemini_client()))
        intel = result["meeting_intelligence"]
        assert "Alice" in intel.participants

    def test_extracts_summary(self):
        state = _make_state()
        result = asyncio.run(Meeting_Agent(state, gemini_client=_make_gemini_client()))
        intel = result["meeting_intelligence"]
        assert intel.summary

    def test_handles_markdown_code_fences(self):
        fenced = "```json\n" + _GEMINI_RESPONSE_JSON + "\n```"
        state = _make_state()
        result = asyncio.run(Meeting_Agent(state, gemini_client=_make_gemini_client(fenced)))
        intel = result["meeting_intelligence"]
        assert len(intel.action_items) == 3

    def test_gemini_failure_returns_error(self):
        client = AsyncMock()
        client.generate = AsyncMock(side_effect=Exception("API error"))
        state = _make_state()
        result = asyncio.run(Meeting_Agent(state, gemini_client=client))
        assert result["meeting_intelligence"] is None
        assert any("Failed to extract" in e for e in result["errors"])

    def test_no_gemini_client_returns_error(self):
        state = _make_state()
        result = asyncio.run(Meeting_Agent(state, gemini_client=None))
        assert result["meeting_intelligence"] is None
        assert any("GeminiClient not available" in e for e in result["errors"])


# ---------------------------------------------------------------------------
# Tests: Short transcript rejection
# ---------------------------------------------------------------------------

class TestMeetingAgentShortTranscript:
    """Test short transcript rejection (<10 words)."""

    def test_empty_transcript_rejected(self):
        state = _make_state("")
        result = asyncio.run(Meeting_Agent(state, gemini_client=_make_gemini_client()))
        assert result["meeting_intelligence"] is None
        assert any("too short" in e.lower() for e in result["errors"])

    def test_nine_words_rejected(self):
        state = _make_state("one two three four five six seven eight nine")
        result = asyncio.run(Meeting_Agent(state, gemini_client=_make_gemini_client()))
        assert result["meeting_intelligence"] is None
        assert any("too short" in e.lower() for e in result["errors"])

    def test_ten_words_accepted(self):
        state = _make_state("one two three four five six seven eight nine ten")
        result = asyncio.run(Meeting_Agent(state, gemini_client=_make_gemini_client()))
        intel = result["meeting_intelligence"]
        assert intel is not None


# ---------------------------------------------------------------------------
# Tests: Jira ticket creation gating
# ---------------------------------------------------------------------------

class TestMeetingAgentJiraGating:
    """Test Jira ticket creation gating (only when owner AND description non-empty)."""

    def test_creates_ticket_when_owner_and_description_present(self):
        jira = _make_jira_mcp()
        state = _make_state()
        result = asyncio.run(Meeting_Agent(
            state, gemini_client=_make_gemini_client(), jira_mcp=jira,
        ))
        # Two items have both owner and description: Bob and Carol
        assert jira.create_ticket.call_count == 2

    def test_no_ticket_when_owner_missing(self):
        response = json.dumps({
            "summary": "Test meeting",
            "action_items": [
                {"description": "Do something", "owner": None, "deadline": None},
            ],
            "decisions": ["Decision one"],
            "participants": ["Alice"],
        })
        jira = _make_jira_mcp()
        state = _make_state()
        result = asyncio.run(Meeting_Agent(
            state, gemini_client=_make_gemini_client(response), jira_mcp=jira,
        ))
        jira.create_ticket.assert_not_called()

    def test_no_ticket_when_description_empty(self):
        response = json.dumps({
            "summary": "Test meeting",
            "action_items": [
                {"description": "", "owner": "Bob", "deadline": None},
            ],
            "decisions": ["Decision one"],
            "participants": ["Alice"],
        })
        jira = _make_jira_mcp()
        state = _make_state()
        result = asyncio.run(Meeting_Agent(
            state, gemini_client=_make_gemini_client(response), jira_mcp=jira,
        ))
        jira.create_ticket.assert_not_called()

    def test_no_ticket_when_owner_empty_string(self):
        response = json.dumps({
            "summary": "Test meeting",
            "action_items": [
                {"description": "Do something", "owner": "", "deadline": None},
            ],
            "decisions": ["Decision one"],
            "participants": ["Alice"],
        })
        jira = _make_jira_mcp()
        state = _make_state()
        result = asyncio.run(Meeting_Agent(
            state, gemini_client=_make_gemini_client(response), jira_mcp=jira,
        ))
        jira.create_ticket.assert_not_called()

    def test_jira_failure_does_not_crash(self):
        jira = AsyncMock()
        jira.create_ticket = AsyncMock(side_effect=Exception("Jira down"))
        state = _make_state()
        result = asyncio.run(Meeting_Agent(
            state, gemini_client=_make_gemini_client(), jira_mcp=jira,
        ))
        assert result["meeting_intelligence"] is not None

    def test_no_jira_mcp_skips_ticket_creation(self):
        state = _make_state()
        result = asyncio.run(Meeting_Agent(
            state, gemini_client=_make_gemini_client(), jira_mcp=None,
        ))
        intel = result["meeting_intelligence"]
        assert intel is not None
        assert all(ai.jira_ticket_id is None for ai in intel.action_items)


# ---------------------------------------------------------------------------
# Tests: ChromaDB storage
# ---------------------------------------------------------------------------

class TestMeetingAgentChromaDBStorage:
    """Test ChromaDB storage after generation."""

    def test_context_engine_store_called(self):
        context_engine = MagicMock()
        context_engine.store = MagicMock(return_value="doc-id")
        state = _make_state()
        asyncio.run(Meeting_Agent(
            state,
            gemini_client=_make_gemini_client(),
            context_engine=context_engine,
        ))
        context_engine.store.assert_called_once()

    def test_store_uses_meeting_source_type(self):
        context_engine = MagicMock()
        context_engine.store = MagicMock(return_value="doc-id")
        state = _make_state()
        asyncio.run(Meeting_Agent(
            state,
            gemini_client=_make_gemini_client(),
            context_engine=context_engine,
        ))
        call_args = context_engine.store.call_args
        metadata = call_args[0][1]
        assert metadata["source_type"] == "meeting"

    def test_store_includes_participants(self):
        context_engine = MagicMock()
        context_engine.store = MagicMock(return_value="doc-id")
        state = _make_state()
        asyncio.run(Meeting_Agent(
            state,
            gemini_client=_make_gemini_client(),
            context_engine=context_engine,
        ))
        call_args = context_engine.store.call_args
        metadata = call_args[0][1]
        assert "Alice" in metadata["related_users"]

    def test_storage_failure_does_not_crash(self):
        context_engine = MagicMock()
        context_engine.store = MagicMock(side_effect=Exception("DB down"))
        state = _make_state()
        result = asyncio.run(Meeting_Agent(
            state,
            gemini_client=_make_gemini_client(),
            context_engine=context_engine,
        ))
        assert result["meeting_intelligence"] is not None

    def test_no_storage_on_short_transcript(self):
        context_engine = MagicMock()
        context_engine.store = MagicMock(return_value="doc-id")
        state = _make_state("too short")
        asyncio.run(Meeting_Agent(
            state,
            gemini_client=_make_gemini_client(),
            context_engine=context_engine,
        ))
        context_engine.store.assert_not_called()
