"""Unit tests for the Activity Agent.

Covers:
- Activity data collection from all MCP servers
- MCP unavailability produces warnings naming the service
- ActivitySummary entries have valid source types and timestamps
- ChromaDB storage is called after generation
"""

import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.agents.activity_agent import Activity_Agent
from backend.models.activity import ActivityEntry, ActivitySummary
from backend.models.enums import SourceType
from backend.models.mcp import Commit, Meeting, PR, Ticket


# ---------------------------------------------------------------------------
# Helpers — mock MCP data
# ---------------------------------------------------------------------------

def _mock_commits():
    return [
        Commit(
            sha="abc123",
            message="fix: resolve bug",
            author="alice",
            timestamp=datetime(2025, 1, 15, 10, 0, tzinfo=timezone.utc),
            files_changed=["main.py"],
        ),
    ]


def _mock_prs():
    return [
        PR(
            id="PR-1",
            title="Add feature X",
            author="alice",
            state="open",
            created_at=datetime(2025, 1, 14, 8, 0, tzinfo=timezone.utc),
            updated_at=datetime(2025, 1, 15, 9, 0, tzinfo=timezone.utc),
        ),
    ]


def _mock_tickets():
    return [
        Ticket(
            id="WORK-100",
            title="Implement retry",
            status="in_progress",
            assignee="alice",
            priority="high",
        ),
    ]


def _mock_meetings():
    return [
        Meeting(
            id="mtg-1",
            title="Sprint Planning",
            start_time=datetime(2025, 1, 15, 10, 0, tzinfo=timezone.utc),
            end_time=datetime(2025, 1, 15, 11, 0, tzinfo=timezone.utc),
            participants=["alice", "bob"],
        ),
    ]


def _make_git_mcp():
    git = AsyncMock()
    git.get_recent_commits = AsyncMock(return_value=_mock_commits())
    git.get_pull_requests = AsyncMock(return_value=_mock_prs())
    return git


def _make_jira_mcp():
    jira = AsyncMock()
    jira.get_assigned_tasks = AsyncMock(return_value=_mock_tickets())
    return jira


def _make_calendar_mcp():
    cal = AsyncMock()
    cal.get_meetings = AsyncMock(return_value=_mock_meetings())
    return cal


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestActivityAgentCollection:
    """Activity data is collected from all MCP servers."""

    def test_collects_from_all_servers(self):
        state = {"user_id": "alice"}
        result = asyncio.run(Activity_Agent(
            state,
            git_mcp=_make_git_mcp(),
            jira_mcp=_make_jira_mcp(),
            calendar_mcp=_make_calendar_mcp(),
        ))
        summary = result["activity_summary"]
        assert isinstance(summary, ActivitySummary)
        sources = {e.source for e in summary.entries}
        assert SourceType.COMMIT in sources
        assert SourceType.PR in sources
        assert SourceType.TICKET in sources
        assert SourceType.MEETING in sources

    def test_returns_updated_state_with_summary(self):
        state = {"user_id": "alice", "request_type": "activity"}
        result = asyncio.run(Activity_Agent(state, git_mcp=_make_git_mcp()))
        assert "activity_summary" in result
        assert result["request_type"] == "activity"

    def test_no_mcp_servers_returns_empty_entries(self):
        state = {"user_id": "alice"}
        result = asyncio.run(Activity_Agent(state))
        summary = result["activity_summary"]
        assert summary.entries == []
        assert summary.warnings == []


class TestActivityAgentWarnings:
    """MCP unavailability produces warnings naming the service."""

    def test_git_unavailable_produces_warning(self):
        git = AsyncMock()
        git.get_recent_commits = AsyncMock(side_effect=ConnectionError("down"))
        state = {"user_id": "alice"}
        result = asyncio.run(Activity_Agent(state, git_mcp=git))
        summary = result["activity_summary"]
        assert any("Git" in w for w in summary.warnings)

    def test_jira_unavailable_produces_warning(self):
        jira = AsyncMock()
        jira.get_assigned_tasks = AsyncMock(side_effect=TimeoutError("timeout"))
        state = {"user_id": "alice"}
        result = asyncio.run(Activity_Agent(state, jira_mcp=jira))
        summary = result["activity_summary"]
        assert any("Jira" in w for w in summary.warnings)

    def test_calendar_unavailable_produces_warning(self):
        cal = AsyncMock()
        cal.get_meetings = AsyncMock(side_effect=Exception("unreachable"))
        state = {"user_id": "alice"}
        result = asyncio.run(Activity_Agent(state, calendar_mcp=cal))
        summary = result["activity_summary"]
        assert any("Calendar" in w for w in summary.warnings)

    def test_multiple_unavailable_produces_multiple_warnings(self):
        git = AsyncMock()
        git.get_recent_commits = AsyncMock(side_effect=ConnectionError("down"))
        jira = AsyncMock()
        jira.get_assigned_tasks = AsyncMock(side_effect=Exception("down"))
        cal = AsyncMock()
        cal.get_meetings = AsyncMock(side_effect=Exception("down"))
        state = {"user_id": "alice"}
        result = asyncio.run(Activity_Agent(
            state, git_mcp=git, jira_mcp=jira, calendar_mcp=cal,
        ))
        summary = result["activity_summary"]
        assert len(summary.warnings) == 3

    def test_partial_failure_still_collects_available_data(self):
        git = AsyncMock()
        git.get_recent_commits = AsyncMock(side_effect=ConnectionError("down"))
        state = {"user_id": "alice"}
        result = asyncio.run(Activity_Agent(
            state, git_mcp=git, jira_mcp=_make_jira_mcp(),
        ))
        summary = result["activity_summary"]
        assert len(summary.warnings) == 1
        assert len(summary.entries) > 0
        assert all(e.source == SourceType.TICKET for e in summary.entries)


class TestActivityAgentEntryValidation:
    """ActivitySummary entries have valid source types and timestamps."""

    def test_all_entries_have_valid_source_type(self):
        state = {"user_id": "alice"}
        result = asyncio.run(Activity_Agent(
            state,
            git_mcp=_make_git_mcp(),
            jira_mcp=_make_jira_mcp(),
            calendar_mcp=_make_calendar_mcp(),
        ))
        for entry in result["activity_summary"].entries:
            assert isinstance(entry.source, SourceType)

    def test_all_entries_have_non_null_timestamp(self):
        state = {"user_id": "alice"}
        result = asyncio.run(Activity_Agent(
            state,
            git_mcp=_make_git_mcp(),
            jira_mcp=_make_jira_mcp(),
            calendar_mcp=_make_calendar_mcp(),
        ))
        for entry in result["activity_summary"].entries:
            assert entry.timestamp is not None
            assert isinstance(entry.timestamp, datetime)


class TestActivityAgentChromaDBStorage:
    """ChromaDB storage is called after generation."""

    def test_context_engine_store_called(self):
        context_engine = MagicMock()
        context_engine.store = MagicMock(return_value="doc-id")
        state = {"user_id": "alice"}
        asyncio.run(Activity_Agent(
            state,
            git_mcp=_make_git_mcp(),
            context_engine=context_engine,
        ))
        context_engine.store.assert_called_once()

    def test_context_engine_not_called_when_no_entries(self):
        context_engine = MagicMock()
        context_engine.store = MagicMock(return_value="doc-id")
        state = {"user_id": "alice"}
        asyncio.run(Activity_Agent(state, context_engine=context_engine))
        context_engine.store.assert_not_called()

    def test_storage_failure_does_not_crash_agent(self):
        context_engine = MagicMock()
        context_engine.store = MagicMock(side_effect=Exception("DB down"))
        state = {"user_id": "alice"}
        result = asyncio.run(Activity_Agent(
            state,
            git_mcp=_make_git_mcp(),
            context_engine=context_engine,
        ))
        assert "activity_summary" in result
