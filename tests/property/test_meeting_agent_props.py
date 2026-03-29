"""Property-based tests for the Meeting Agent.

Covers:
- Property 4: Meeting intelligence extraction structure
- Property 5: Jira ticket creation gating
- Property 6: Short transcript rejection
"""

import asyncio
import json
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

from hypothesis import given, settings, HealthCheck, assume
from hypothesis import strategies as st

from backend.agents.meeting_agent import Meeting_Agent
from backend.models.meeting import ActionItem, MeetingIntelligence
from backend.models.mcp import Ticket


# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

# Generate a word: lowercase letters, at least 1 char
_word = st.text(
    alphabet=st.characters(whitelist_categories=("Ll",)),
    min_size=1,
    max_size=10,
)

# Generate a valid transcript with 10+ words
_valid_transcript = st.lists(
    _word,
    min_size=10,
    max_size=30,
).map(lambda words: " ".join(words))

# Generate a short transcript with <10 words (including empty)
_short_transcript = st.lists(
    _word,
    min_size=0,
    max_size=9,
).map(lambda words: " ".join(words))

# Generate action items for the mock Gemini response
_owner_strategy = st.one_of(
    st.none(),
    st.just(""),
    st.text(
        alphabet=st.characters(whitelist_categories=("Ll",)),
        min_size=1,
        max_size=8,
    ),
)

_description_strategy = st.one_of(
    st.just(""),
    st.text(
        alphabet=st.characters(whitelist_categories=("Ll", "Zs")),
        min_size=1,
        max_size=30,
    ).filter(lambda s: s.strip() != ""),
)

_action_item_strategy = st.fixed_dictionaries({
    "description": _description_strategy,
    "owner": _owner_strategy,
    "deadline": st.none(),
})

# Generate a full Gemini response with at least 1 action item and 1 decision
_gemini_response_strategy = st.fixed_dictionaries({
    "summary": st.text(min_size=5, max_size=50).filter(lambda s: s.strip() != ""),
    "action_items": st.lists(
        st.fixed_dictionaries({
            "description": st.text(
                alphabet=st.characters(whitelist_categories=("Ll", "Zs")),
                min_size=1,
                max_size=30,
            ).filter(lambda s: s.strip() != ""),
            "owner": st.one_of(
                st.none(),
                st.text(
                    alphabet=st.characters(whitelist_categories=("Ll",)),
                    min_size=1,
                    max_size=8,
                ),
            ),
            "deadline": st.none(),
        }),
        min_size=1,
        max_size=5,
    ),
    "decisions": st.lists(
        st.text(min_size=3, max_size=30).filter(lambda s: s.strip() != ""),
        min_size=1,
        max_size=5,
    ),
    "participants": st.lists(
        st.text(
            alphabet=st.characters(whitelist_categories=("Ll",)),
            min_size=2,
            max_size=8,
        ),
        min_size=1,
        max_size=4,
    ),
})


def _make_gemini_client(response_dict: dict):
    """Create a mock GeminiClient returning the given dict as JSON."""
    client = AsyncMock()
    mock_response = MagicMock()
    mock_response.text = json.dumps(response_dict)
    client.generate = AsyncMock(return_value=mock_response)
    return client


_PBT_SETTINGS = settings(
    max_examples=10,
    suppress_health_check=[HealthCheck.too_slow],
    deadline=None,
)


# ===================================================================
# Property 4: Meeting intelligence extraction structure
# ===================================================================

class TestMeetingIntelligenceStructureProperty:
    """For any valid transcript (10+ words), result must have non-empty
    action_items and decisions lists, each ActionItem has non-empty description."""

    @given(
        transcript=_valid_transcript,
        gemini_response=_gemini_response_strategy,
    )
    @_PBT_SETTINGS
    def test_valid_transcript_produces_structured_intelligence(self, transcript, gemini_response):
        """**Validates: Requirements 2.1, 2.2**"""
        assume(len(transcript.split()) >= 10)

        client = _make_gemini_client(gemini_response)
        state = {
            "user_id": "testuser",
            "input_data": {"transcript": transcript},
            "errors": [],
        }
        result = asyncio.run(Meeting_Agent(state, gemini_client=client))
        intel = result["meeting_intelligence"]

        assert intel is not None, "MeetingIntelligence must not be None for valid transcript"
        assert isinstance(intel, MeetingIntelligence)
        assert len(intel.action_items) > 0, "action_items must be non-empty"
        assert len(intel.decisions) > 0, "decisions must be non-empty"

        for item in intel.action_items:
            assert item.description, f"ActionItem description must be non-empty, got: {item.description!r}"


# ===================================================================
# Property 5: Jira ticket creation gating
# ===================================================================

class TestJiraTicketCreationGatingProperty:
    """create_ticket called iff owner AND description non-empty."""

    @given(
        transcript=_valid_transcript,
        action_items=st.lists(
            _action_item_strategy,
            min_size=1,
            max_size=5,
        ),
    )
    @_PBT_SETTINGS
    def test_jira_gating_respects_owner_and_description(self, transcript, action_items):
        """**Validates: Requirements 2.3**"""
        assume(len(transcript.split()) >= 10)

        gemini_response = {
            "summary": "Test meeting summary for property test",
            "action_items": action_items,
            "decisions": ["A decision was made"],
            "participants": ["Alice"],
        }

        client = _make_gemini_client(gemini_response)
        jira = AsyncMock()
        jira.create_ticket = AsyncMock(return_value=Ticket(
            id="WORK-TEST",
            title="test",
            status="open",
            assignee="test",
            priority="medium",
        ))

        state = {
            "user_id": "testuser",
            "input_data": {"transcript": transcript},
            "errors": [],
        }
        result = asyncio.run(Meeting_Agent(
            state, gemini_client=client, jira_mcp=jira,
        ))

        # Count how many items should trigger ticket creation
        expected_calls = sum(
            1 for ai in action_items
            if ai.get("owner") and ai["owner"].strip()
            and ai.get("description") and ai["description"].strip()
        )

        assert jira.create_ticket.call_count == expected_calls, (
            f"Expected {expected_calls} create_ticket calls, "
            f"got {jira.create_ticket.call_count}. "
            f"Action items: {action_items}"
        )


# ===================================================================
# Property 6: Short transcript rejection
# ===================================================================

class TestShortTranscriptRejectionProperty:
    """For any string <10 words, must return error, no MeetingIntelligence."""

    @given(transcript=_short_transcript)
    @_PBT_SETTINGS
    def test_short_transcript_returns_error_no_intelligence(self, transcript):
        """**Validates: Requirements 2.4**"""
        assume(len(transcript.split()) < 10)

        client = _make_gemini_client({
            "summary": "Should not be used",
            "action_items": [{"description": "x", "owner": "y", "deadline": None}],
            "decisions": ["z"],
            "participants": ["a"],
        })

        state = {
            "user_id": "testuser",
            "input_data": {"transcript": transcript},
            "errors": [],
        }
        result = asyncio.run(Meeting_Agent(state, gemini_client=client))

        assert result["meeting_intelligence"] is None, (
            f"Short transcript ({len(transcript.split())} words) must not produce MeetingIntelligence"
        )
        assert len(result["errors"]) > 0, "Must have at least one error for short transcript"
        assert any("too short" in e.lower() or "insufficient" in e.lower() for e in result["errors"]), (
            f"Error must indicate insufficient content, got: {result['errors']}"
        )
