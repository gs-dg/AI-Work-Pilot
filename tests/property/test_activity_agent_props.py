"""Property-based tests for the Activity Agent.

Covers:
- Property 2: Activity entries are categorized with timestamps
- Property 3: MCP unavailability produces warnings
"""

import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock

from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st

from backend.agents.activity_agent import Activity_Agent
from backend.models.activity import ActivityEntry, ActivitySummary
from backend.models.enums import SourceType
from backend.models.mcp import Commit, Meeting, PR, Ticket


# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

_commit_strategy = st.builds(
    Commit,
    sha=st.from_regex(r"[a-f0-9]{7}", fullmatch=True),
    message=st.text(min_size=5, max_size=50).filter(lambda s: s.strip() != ""),
    author=st.text(
        alphabet=st.characters(whitelist_categories=("Ll",)),
        min_size=2, max_size=8,
    ),
    timestamp=st.datetimes(
        min_value=datetime(2024, 1, 1),
        max_value=datetime(2025, 12, 31),
        timezones=st.just(timezone.utc),
    ),
    files_changed=st.lists(st.text(min_size=3, max_size=20), max_size=3),
)

_pr_strategy = st.builds(
    PR,
    id=st.from_regex(r"PR-[0-9]{1,4}", fullmatch=True),
    title=st.text(min_size=5, max_size=50).filter(lambda s: s.strip() != ""),
    author=st.text(
        alphabet=st.characters(whitelist_categories=("Ll",)),
        min_size=2, max_size=8,
    ),
    state=st.sampled_from(["open", "closed"]),
    created_at=st.datetimes(
        min_value=datetime(2024, 1, 1),
        max_value=datetime(2025, 12, 31),
        timezones=st.just(timezone.utc),
    ),
    updated_at=st.datetimes(
        min_value=datetime(2024, 1, 1),
        max_value=datetime(2025, 12, 31),
        timezones=st.just(timezone.utc),
    ),
)

_ticket_strategy = st.builds(
    Ticket,
    id=st.from_regex(r"WORK-[0-9]{1,4}", fullmatch=True),
    title=st.text(min_size=5, max_size=50).filter(lambda s: s.strip() != ""),
    status=st.sampled_from(["open", "in_progress", "blocked", "done"]),
    assignee=st.text(
        alphabet=st.characters(whitelist_categories=("Ll",)),
        min_size=2, max_size=8,
    ),
    priority=st.sampled_from(["low", "medium", "high"]),
)

_meeting_strategy = st.builds(
    Meeting,
    id=st.from_regex(r"mtg-[0-9]{1,4}", fullmatch=True),
    title=st.text(min_size=5, max_size=50).filter(lambda s: s.strip() != ""),
    start_time=st.datetimes(
        min_value=datetime(2024, 1, 1),
        max_value=datetime(2025, 12, 31),
        timezones=st.just(timezone.utc),
    ),
    end_time=st.datetimes(
        min_value=datetime(2024, 1, 1),
        max_value=datetime(2025, 12, 31),
        timezones=st.just(timezone.utc),
    ),
    participants=st.lists(
        st.text(alphabet=st.characters(whitelist_categories=("Ll",)), min_size=2, max_size=8),
        min_size=1, max_size=4,
    ),
)

# Which MCP servers are unreachable (True = unreachable)
_mcp_availability = st.fixed_dictionaries({
    "git": st.booleans(),
    "jira": st.booleans(),
    "calendar": st.booleans(),
})

_PBT_SETTINGS = settings(
    max_examples=10,
    suppress_health_check=[HealthCheck.too_slow],
    deadline=None,
)


# ===================================================================
# Property 2: Activity entries are categorized with timestamps
# Feature: ai-work-copilot, Property 2: Activity entries are categorized with timestamps
# ===================================================================

class TestActivityCategorizationProperty:
    """For any set of raw activity data, entries must have valid SourceType and non-null timestamp."""

    @given(
        commits=st.lists(_commit_strategy, min_size=0, max_size=3),
        prs=st.lists(_pr_strategy, min_size=0, max_size=3),
        tickets=st.lists(_ticket_strategy, min_size=0, max_size=3),
        meetings=st.lists(_meeting_strategy, min_size=0, max_size=3),
    )
    @_PBT_SETTINGS
    def test_entries_have_valid_source_and_timestamp(self, commits, prs, tickets, meetings):
        """**Validates: Requirements 1.2**"""
        git_mcp = AsyncMock()
        git_mcp.get_recent_commits = AsyncMock(return_value=commits)
        git_mcp.get_pull_requests = AsyncMock(return_value=prs)

        jira_mcp = AsyncMock()
        jira_mcp.get_assigned_tasks = AsyncMock(return_value=tickets)

        cal_mcp = AsyncMock()
        cal_mcp.get_meetings = AsyncMock(return_value=meetings)

        state = {"user_id": "testuser"}
        result = asyncio.run(Activity_Agent(
            state,
            git_mcp=git_mcp,
            jira_mcp=jira_mcp,
            calendar_mcp=cal_mcp,
        ))
        summary = result["activity_summary"]
        assert isinstance(summary, ActivitySummary)

        valid_sources = set(SourceType)
        for entry in summary.entries:
            assert entry.source in valid_sources, f"Invalid source: {entry.source}"
            assert entry.timestamp is not None, "Timestamp must not be None"
            assert isinstance(entry.timestamp, datetime), "Timestamp must be a datetime"


# ===================================================================
# Property 3: MCP unavailability produces warnings
# Feature: ai-work-copilot, Property 3: MCP unavailability produces warnings
# ===================================================================

class TestMCPUnavailabilityWarningsProperty:
    """For any subset of unreachable MCP servers, warnings list must contain
    exactly one warning per unreachable server naming the service."""

    @given(availability=_mcp_availability)
    @_PBT_SETTINGS
    def test_warnings_match_unreachable_servers(self, availability):
        """**Validates: Requirements 1.3**"""
        service_names = {
            "git": "Git",
            "jira": "Jira",
            "calendar": "Calendar",
        }

        def _make_mcp(key):
            mcp = AsyncMock()
            if availability[key]:  # True means unreachable
                for attr in dir(mcp):
                    if not attr.startswith("_"):
                        try:
                            getattr(mcp, attr).side_effect = ConnectionError(f"{key} down")
                        except (AttributeError, TypeError):
                            pass
                mcp.get_recent_commits = AsyncMock(side_effect=ConnectionError(f"{key} down"))
                mcp.get_pull_requests = AsyncMock(side_effect=ConnectionError(f"{key} down"))
                mcp.get_assigned_tasks = AsyncMock(side_effect=ConnectionError(f"{key} down"))
                mcp.get_meetings = AsyncMock(side_effect=ConnectionError(f"{key} down"))
            else:
                mcp.get_recent_commits = AsyncMock(return_value=[])
                mcp.get_pull_requests = AsyncMock(return_value=[])
                mcp.get_assigned_tasks = AsyncMock(return_value=[])
                mcp.get_meetings = AsyncMock(return_value=[])
            return mcp

        state = {"user_id": "testuser"}
        result = asyncio.run(Activity_Agent(
            state,
            git_mcp=_make_mcp("git"),
            jira_mcp=_make_mcp("jira"),
            calendar_mcp=_make_mcp("calendar"),
        ))
        summary = result["activity_summary"]

        expected_unreachable = {
            name for key, name in service_names.items() if availability[key]
        }

        # Exactly one warning per unreachable server
        assert len(summary.warnings) == len(expected_unreachable), (
            f"Expected {len(expected_unreachable)} warnings, got {len(summary.warnings)}: {summary.warnings}"
        )

        # Each warning names the service
        for name in expected_unreachable:
            assert any(name in w for w in summary.warnings), (
                f"Expected warning naming '{name}', got: {summary.warnings}"
            )
