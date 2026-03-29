"""Unit tests for the Standup Agent.

Covers:
- Completed items go to yesterday
- Open tickets and action items go to today
- Blocked tickets and stale PRs go to blockers
- Empty data produces empty sections
- Mock GeminiClient and data sources
"""

import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest

from backend.agents.standup_agent import Standup_Agent, _classify_items
from backend.models.activity import ActivityEntry, ActivitySummary
from backend.models.enums import SourceType
from backend.models.meeting import ActionItem, MeetingIntelligence
from backend.models.mcp import PR, Ticket
from backend.models.standup import StandupReport


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_NOW = datetime.now(timezone.utc)


def _make_activity_summary(entries: list[ActivityEntry] | None = None) -> ActivitySummary:
    return ActivitySummary(
        user_id="alice",
        date=_NOW,
        entries=entries or [],
    )


def _make_meeting_intelligence(action_items: list[ActionItem] | None = None) -> MeetingIntelligence:
    return MeetingIntelligence(
        transcript_id="t-1",
        summary="Sprint planning discussion",
        action_items=action_items or [],
        decisions=["Use blue-green deployment"],
        participants=["alice", "bob"],
        meeting_date=_NOW,
    )


def _make_state(
    activity_summary: ActivitySummary | None = None,
    meeting_intelligence: MeetingIntelligence | None = None,
) -> dict:
    state: dict = {"user_id": "alice", "errors": []}
    if activity_summary is not None:
        state["activity_summary"] = activity_summary
    if meeting_intelligence is not None:
        state["meeting_intelligence"] = meeting_intelligence
    return state


# ---------------------------------------------------------------------------
# Tests: Completed items → yesterday
# ---------------------------------------------------------------------------

class TestStandupYesterday:
    """Completed items go to yesterday."""

    def test_done_ticket_in_yesterday(self):
        tickets = [Ticket(id="T-1", title="Fix login bug", status="done")]
        state = _make_state()
        result = asyncio.run(Standup_Agent(state, tickets=tickets))
        report = result["standup_report"]
        assert "Fix login bug" in report.yesterday

    def test_closed_ticket_in_yesterday(self):
        tickets = [Ticket(id="T-2", title="Close old issue", status="closed")]
        state = _make_state()
        result = asyncio.run(Standup_Agent(state, tickets=tickets))
        assert "Close old issue" in result["standup_report"].yesterday

    def test_resolved_ticket_in_yesterday(self):
        tickets = [Ticket(id="T-3", title="Resolved item", status="resolved")]
        state = _make_state()
        result = asyncio.run(Standup_Agent(state, tickets=tickets))
        assert "Resolved item" in result["standup_report"].yesterday

    def test_merged_pr_in_yesterday(self):
        prs = [PR(
            id="PR-1", title="Merge feature", author="alice",
            state="merged", created_at=_NOW, updated_at=_NOW,
        )]
        state = _make_state()
        result = asyncio.run(Standup_Agent(state, prs=prs))
        assert "Merge feature" in result["standup_report"].yesterday

    def test_activity_entry_with_done_status_in_yesterday(self):
        entry = ActivityEntry(
            source=SourceType.TICKET, title="Completed task",
            description="Done", timestamp=_NOW,
            metadata={"status": "done"},
        )
        summary = _make_activity_summary([entry])
        state = _make_state(activity_summary=summary)
        result = asyncio.run(Standup_Agent(state))
        assert "Completed task" in result["standup_report"].yesterday


# ---------------------------------------------------------------------------
# Tests: Open tickets and action items → today
# ---------------------------------------------------------------------------

class TestStandupToday:
    """Open tickets and action items go to today."""

    def test_open_ticket_in_today(self):
        tickets = [Ticket(id="T-4", title="Implement retry", status="open")]
        state = _make_state()
        result = asyncio.run(Standup_Agent(state, tickets=tickets))
        assert "Implement retry" in result["standup_report"].today

    def test_in_progress_ticket_in_today(self):
        tickets = [Ticket(id="T-5", title="WIP feature", status="in_progress")]
        state = _make_state()
        result = asyncio.run(Standup_Agent(state, tickets=tickets))
        assert "WIP feature" in result["standup_report"].today

    def test_meeting_action_item_in_today(self):
        items = [ActionItem(description="Update CI pipeline", owner="alice")]
        intel = _make_meeting_intelligence(action_items=items)
        state = _make_state(meeting_intelligence=intel)
        result = asyncio.run(Standup_Agent(state))
        assert "Update CI pipeline" in result["standup_report"].today

    def test_fresh_open_pr_in_today(self):
        prs = [PR(
            id="PR-2", title="New PR", author="alice",
            state="open", created_at=_NOW, updated_at=_NOW,
        )]
        state = _make_state()
        result = asyncio.run(Standup_Agent(state, prs=prs))
        assert "New PR" in result["standup_report"].today


# ---------------------------------------------------------------------------
# Tests: Blocked tickets and stale PRs → blockers
# ---------------------------------------------------------------------------

class TestStandupBlockers:
    """Blocked tickets and stale PRs go to blockers."""

    def test_blocked_ticket_in_blockers(self):
        tickets = [Ticket(id="T-6", title="Blocked task", status="open", blocked=True)]
        state = _make_state()
        result = asyncio.run(Standup_Agent(state, tickets=tickets))
        assert "Blocked task" in result["standup_report"].blockers

    def test_blocked_status_ticket_in_blockers(self):
        tickets = [Ticket(id="T-7", title="Status blocked", status="blocked")]
        state = _make_state()
        result = asyncio.run(Standup_Agent(state, tickets=tickets))
        assert "Status blocked" in result["standup_report"].blockers

    def test_stale_pr_in_blockers(self):
        stale_time = _NOW - timedelta(days=2)
        prs = [PR(
            id="PR-3", title="Stale PR", author="alice",
            state="open", created_at=stale_time, updated_at=stale_time,
        )]
        state = _make_state()
        result = asyncio.run(Standup_Agent(state, prs=prs))
        assert "Stale PR" in result["standup_report"].blockers


# ---------------------------------------------------------------------------
# Tests: Empty data → empty sections
# ---------------------------------------------------------------------------

class TestStandupEmptyData:
    """Empty data produces empty sections."""

    def test_no_data_produces_empty_report(self):
        state = _make_state()
        result = asyncio.run(Standup_Agent(state))
        report = result["standup_report"]
        assert isinstance(report, StandupReport)
        assert report.yesterday == []
        assert report.today == []
        assert report.blockers == []

    def test_empty_activity_summary_produces_empty_sections(self):
        summary = _make_activity_summary([])
        state = _make_state(activity_summary=summary)
        result = asyncio.run(Standup_Agent(state))
        report = result["standup_report"]
        assert report.yesterday == []
        assert report.today == []
        assert report.blockers == []

    def test_empty_tickets_and_prs(self):
        state = _make_state()
        result = asyncio.run(Standup_Agent(state, tickets=[], prs=[]))
        report = result["standup_report"]
        assert report.yesterday == []
        assert report.today == []
        assert report.blockers == []


# ---------------------------------------------------------------------------
# Tests: GeminiClient and state handling
# ---------------------------------------------------------------------------

class TestStandupAgentState:
    """Mock GeminiClient and data sources."""

    def test_returns_standup_report_in_state(self):
        state = _make_state()
        result = asyncio.run(Standup_Agent(state))
        assert "standup_report" in result
        assert isinstance(result["standup_report"], StandupReport)

    def test_preserves_existing_state(self):
        state = _make_state()
        state["request_type"] = "standup"
        result = asyncio.run(Standup_Agent(state))
        assert result["request_type"] == "standup"

    def test_user_id_propagated(self):
        state = _make_state()
        result = asyncio.run(Standup_Agent(state))
        assert result["standup_report"].user_id == "alice"

    def test_gemini_client_accepted(self):
        """Agent accepts gemini_client without error."""
        client = AsyncMock()
        state = _make_state()
        result = asyncio.run(Standup_Agent(state, gemini_client=client))
        assert result["standup_report"] is not None

    def test_combined_data_sources(self):
        """All data sources contribute to the report."""
        entry = ActivityEntry(
            source=SourceType.TICKET, title="Activity done",
            description="Done", timestamp=_NOW,
            metadata={"status": "done"},
        )
        summary = _make_activity_summary([entry])
        items = [ActionItem(description="Action for today", owner="alice")]
        intel = _make_meeting_intelligence(action_items=items)
        tickets = [Ticket(id="T-8", title="Open ticket", status="open")]
        stale_time = _NOW - timedelta(days=2)
        prs = [PR(
            id="PR-4", title="Stale review", author="bob",
            state="open", created_at=stale_time, updated_at=stale_time,
        )]

        state = _make_state(activity_summary=summary, meeting_intelligence=intel)
        result = asyncio.run(Standup_Agent(state, tickets=tickets, prs=prs))
        report = result["standup_report"]

        assert "Activity done" in report.yesterday
        assert "Action for today" in report.today
        assert "Open ticket" in report.today
        assert "Stale review" in report.blockers
