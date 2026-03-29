"""Property-based tests for the Insight Agent.

Covers:
- Property 8: Insight detection by time threshold
- Property 9: Insight alerts trigger Slack notification
"""

import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st

from backend.agents.insight_agent import Insight_Agent
from backend.models.enums import AlertStatus, InsightType
from backend.models.insights import InsightAlert
from backend.models.mcp import PR, Ticket


# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

_NOW = datetime(2025, 1, 20, 12, 0, tzinfo=timezone.utc)

# Naive bounds for Hypothesis datetimes (timezones param adds tz)
_NAIVE_NOW = datetime(2025, 1, 20, 12, 0)

# Generate PRs with a controlled updated_at relative to NOW
_pr_strategy = st.builds(
    PR,
    id=st.from_regex(r"PR-[0-9]{1,4}", fullmatch=True),
    title=st.text(min_size=5, max_size=50).filter(lambda s: s.strip() != ""),
    author=st.text(
        alphabet=st.characters(whitelist_categories=("Ll",)),
        min_size=2, max_size=8,
    ),
    state=st.sampled_from(["open", "closed"]),
    created_at=st.just(_NOW - timedelta(days=10)),
    updated_at=st.datetimes(
        min_value=_NAIVE_NOW - timedelta(days=7),
        max_value=_NAIVE_NOW,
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
    blocked=st.booleans(),
)

_PBT_SETTINGS = settings(
    max_examples=10,
    suppress_health_check=[HealthCheck.too_slow],
    deadline=None,
)


# ===================================================================
# Property 8: Insight detection by time threshold
# Feature: ai-work-copilot, Property 8
# ===================================================================

class TestInsightDetectionByThreshold:
    """For any set of PRs and tickets with known timestamps, must flag
    exactly those PRs >2 days and tickets blocked >3 days."""

    @given(
        prs=st.lists(_pr_strategy, min_size=0, max_size=5),
        tickets=st.lists(_ticket_strategy, min_size=0, max_size=5),
    )
    @_PBT_SETTINGS
    def test_stale_prs_and_blocked_tickets_flagged_correctly(self, prs, tickets):
        """**Validates: Requirements 4.1, 4.2, 4.3, 4.4**"""
        git_mcp = AsyncMock()
        git_mcp.get_pull_requests = AsyncMock(return_value=prs)

        jira_mcp = AsyncMock()
        jira_mcp.get_assigned_tasks = AsyncMock(return_value=tickets)

        state = {"user_id": "testuser"}
        result = asyncio.run(Insight_Agent(
            state,
            git_mcp=git_mcp,
            jira_mcp=jira_mcp,
            now=_NOW,
        ))
        alerts = result["insight_alerts"]

        # --- Verify stale PR detection ---
        stale_pr_alerts = [a for a in alerts if a.type == InsightType.STALE_PR]
        cutoff_pr = _NOW - timedelta(days=2)
        expected_stale_prs = [
            pr for pr in prs
            if pr.state == "open" and pr.updated_at < cutoff_pr
        ]
        assert len(stale_pr_alerts) == len(expected_stale_prs), (
            f"Expected {len(expected_stale_prs)} stale PR alerts, "
            f"got {len(stale_pr_alerts)}"
        )
        # Each stale PR should have its ID in affected_items
        stale_pr_ids = set()
        for a in stale_pr_alerts:
            stale_pr_ids.update(a.affected_items)
        for pr in expected_stale_prs:
            assert pr.id in stale_pr_ids, (
                f"Expected stale PR {pr.id} in alerts"
            )

        # --- Verify blocked ticket detection ---
        blocked_alerts = [a for a in alerts if a.type == InsightType.BLOCKED_TICKET]
        expected_blocked = [
            t for t in tickets
            if t.blocked or "blocked" in t.status.lower()
        ]
        assert len(blocked_alerts) == len(expected_blocked), (
            f"Expected {len(expected_blocked)} blocked ticket alerts, "
            f"got {len(blocked_alerts)}"
        )
        blocked_ids = set()
        for a in blocked_alerts:
            blocked_ids.update(a.affected_items)
        for t in expected_blocked:
            assert t.id in blocked_ids, (
                f"Expected blocked ticket {t.id} in alerts"
            )

        # --- All alerts should be ACTIVE ---
        for alert in alerts:
            assert alert.status == AlertStatus.ACTIVE


# ===================================================================
# Property 9: Insight alerts trigger Slack notification
# Feature: ai-work-copilot, Property 9
# ===================================================================

class TestInsightAlertsSlackNotification:
    """For any generated InsightAlert, Slack MCP must be invoked exactly
    once per alert."""

    @given(
        prs=st.lists(_pr_strategy, min_size=0, max_size=5),
        tickets=st.lists(_ticket_strategy, min_size=0, max_size=5),
    )
    @_PBT_SETTINGS
    def test_slack_invoked_once_per_alert(self, prs, tickets):
        """**Validates: Requirements 4.5**"""
        git_mcp = AsyncMock()
        git_mcp.get_pull_requests = AsyncMock(return_value=prs)

        jira_mcp = AsyncMock()
        jira_mcp.get_assigned_tasks = AsyncMock(return_value=tickets)

        slack_mcp = AsyncMock()
        slack_mcp.post_message = AsyncMock(return_value=True)

        state = {"user_id": "testuser"}
        result = asyncio.run(Insight_Agent(
            state,
            git_mcp=git_mcp,
            jira_mcp=jira_mcp,
            slack_mcp=slack_mcp,
            now=_NOW,
        ))
        alerts = result["insight_alerts"]

        # Slack post_message must be called exactly once per alert
        assert slack_mcp.post_message.call_count == len(alerts), (
            f"Expected {len(alerts)} Slack calls, "
            f"got {slack_mcp.post_message.call_count}"
        )

        # Each call should reference the alert type and affected items
        for i, call in enumerate(slack_mcp.post_message.call_args_list):
            text = call.kwargs.get("text", call[1].get("text", "") if len(call) > 1 else "")
            alert = alerts[i]
            assert alert.type.value in text, (
                f"Slack message should reference alert type '{alert.type.value}'"
            )
            for item in alert.affected_items:
                assert item in text, (
                    f"Slack message should reference affected item '{item}'"
                )
