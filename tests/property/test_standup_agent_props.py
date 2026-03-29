"""Property-based tests for the Standup Agent.

Covers:
- Property 7: Standup report section correctness — For any set of work data,
  completed items must be in yesterday, open tickets + action items in today,
  blocked tickets + stale PRs in blockers.
"""

import asyncio
from datetime import datetime, timedelta, timezone

from hypothesis import given, settings, HealthCheck, assume
from hypothesis import strategies as st

from backend.agents.standup_agent import Standup_Agent
from backend.models.activity import ActivityEntry, ActivitySummary
from backend.models.enums import SourceType
from backend.models.meeting import ActionItem, MeetingIntelligence
from backend.models.mcp import PR, Ticket
from backend.models.standup import StandupReport


# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

_NOW = datetime.now(timezone.utc)

_title = st.text(
    alphabet=st.characters(whitelist_categories=("Ll",)),
    min_size=1,
    max_size=15,
)

_completed_status = st.sampled_from(["done", "closed", "resolved", "complete"])
_open_status = st.sampled_from(["open", "in_progress", "in progress", "to do", "todo"])
_blocked_status = st.just("blocked")

# Ticket strategies
_completed_ticket = st.builds(
    Ticket,
    id=st.text(min_size=1, max_size=5).map(lambda s: f"T-{s}"),
    title=_title,
    status=_completed_status,
    blocked=st.just(False),
)

_open_ticket = st.builds(
    Ticket,
    id=st.text(min_size=1, max_size=5).map(lambda s: f"T-{s}"),
    title=_title,
    status=_open_status,
    blocked=st.just(False),
)

_blocked_ticket = st.one_of(
    # blocked flag set
    st.builds(
        Ticket,
        id=st.text(min_size=1, max_size=5).map(lambda s: f"T-{s}"),
        title=_title,
        status=_open_status,
        blocked=st.just(True),
    ),
    # blocked status
    st.builds(
        Ticket,
        id=st.text(min_size=1, max_size=5).map(lambda s: f"T-{s}"),
        title=_title,
        status=_blocked_status,
        blocked=st.just(False),
    ),
)

# PR strategies
_stale_updated_at = st.floats(min_value=2, max_value=30).map(
    lambda days: _NOW - timedelta(days=days)
)

_fresh_updated_at = st.just(_NOW)

_merged_pr = st.builds(
    PR,
    id=st.text(min_size=1, max_size=5).map(lambda s: f"PR-{s}"),
    title=_title,
    author=st.just("dev"),
    state=st.sampled_from(["merged", "closed"]),
    created_at=st.just(_NOW),
    updated_at=st.just(_NOW),
)

_stale_pr = st.builds(
    PR,
    id=st.text(min_size=1, max_size=5).map(lambda s: f"PR-{s}"),
    title=_title,
    author=st.just("dev"),
    state=st.just("open"),
    created_at=_stale_updated_at,
    updated_at=_stale_updated_at,
)

_fresh_pr = st.builds(
    PR,
    id=st.text(min_size=1, max_size=5).map(lambda s: f"PR-{s}"),
    title=_title,
    author=st.just("dev"),
    state=st.just("open"),
    created_at=st.just(_NOW),
    updated_at=_fresh_updated_at,
)

# Action item strategy (non-empty description)
_action_item = st.builds(
    ActionItem,
    description=_title,
    owner=st.one_of(st.none(), _title),
)


_PBT_SETTINGS = settings(
    max_examples=10,
    suppress_health_check=[HealthCheck.too_slow],
    deadline=None,
)


# ===================================================================
# Property 7: Standup report section correctness
# ===================================================================

class TestStandupSectionCorrectnessProperty:
    """For any set of work data, completed items must be in yesterday,
    open tickets + action items in today, blocked tickets + stale PRs
    in blockers."""

    @given(
        completed_tickets=st.lists(_completed_ticket, min_size=0, max_size=3),
        open_tickets=st.lists(_open_ticket, min_size=0, max_size=3),
        blocked_tickets=st.lists(_blocked_ticket, min_size=0, max_size=3),
        merged_prs=st.lists(_merged_pr, min_size=0, max_size=2),
        stale_prs=st.lists(_stale_pr, min_size=0, max_size=2),
        fresh_prs=st.lists(_fresh_pr, min_size=0, max_size=2),
        action_items=st.lists(_action_item, min_size=0, max_size=3),
    )
    @_PBT_SETTINGS
    def test_section_placement_correctness(
        self,
        completed_tickets,
        open_tickets,
        blocked_tickets,
        merged_prs,
        stale_prs,
        fresh_prs,
        action_items,
    ):
        """**Validates: Requirements 3.1, 3.3, 3.4, 3.5**"""
        all_tickets = completed_tickets + open_tickets + blocked_tickets
        all_prs = merged_prs + stale_prs + fresh_prs

        meeting_intel = MeetingIntelligence(
            transcript_id="t-prop",
            summary="Property test meeting",
            action_items=action_items,
            decisions=[],
            participants=[],
            meeting_date=_NOW,
        )

        state = {
            "user_id": "propuser",
            "errors": [],
            "meeting_intelligence": meeting_intel,
        }

        result = asyncio.run(Standup_Agent(
            state,
            tickets=all_tickets,
            prs=all_prs,
        ))
        report = result["standup_report"]
        assert isinstance(report, StandupReport)

        # --- Completed tickets → yesterday ---
        for t in completed_tickets:
            assert t.title in report.yesterday, (
                f"Completed ticket '{t.title}' (status={t.status}) must be in yesterday"
            )

        # --- Open tickets → today ---
        for t in open_tickets:
            assert t.title in report.today, (
                f"Open ticket '{t.title}' (status={t.status}) must be in today"
            )

        # --- Blocked tickets → blockers ---
        for t in blocked_tickets:
            assert t.title in report.blockers, (
                f"Blocked ticket '{t.title}' (status={t.status}, blocked={t.blocked}) "
                f"must be in blockers"
            )

        # --- Merged PRs → yesterday ---
        for pr in merged_prs:
            assert pr.title in report.yesterday, (
                f"Merged PR '{pr.title}' must be in yesterday"
            )

        # --- Stale PRs (open, updated >1 day ago) → blockers ---
        for pr in stale_prs:
            assert pr.title in report.blockers, (
                f"Stale PR '{pr.title}' (updated_at={pr.updated_at}) must be in blockers"
            )

        # --- Fresh open PRs → today ---
        for pr in fresh_prs:
            assert pr.title in report.today, (
                f"Fresh open PR '{pr.title}' must be in today"
            )

        # --- Action items → today ---
        for item in action_items:
            if item.description and item.description.strip():
                assert item.description in report.today, (
                    f"Action item '{item.description}' must be in today"
                )
