"""Unit tests for the Insight Agent.

Covers:
- Stale PR detection (>2 days)
- Blocked ticket detection (>3 days)
- InsightAlert generation with correct types
- Slack notification called for each alert
- Slack failure doesn't crash
- Mock all MCP servers
"""

import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.agents.insight_agent import Insight_Agent
from backend.models.enums import AlertStatus, InsightType
from backend.models.insights import InsightAlert
from backend.models.mcp import PR, Ticket


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

NOW = datetime(2025, 1, 20, 12, 0, tzinfo=timezone.utc)


def _make_pr(pr_id: str, updated_days_ago: int, state: str = "open") -> PR:
    return PR(
        id=pr_id,
        title=f"PR {pr_id}",
        author="alice",
        state=state,
        created_at=NOW - timedelta(days=updated_days_ago + 1),
        updated_at=NOW - timedelta(days=updated_days_ago),
    )


def _make_ticket(
    ticket_id: str, blocked: bool = False, status: str = "open",
) -> Ticket:
    return Ticket(
        id=ticket_id,
        title=f"Ticket {ticket_id}",
        status=status,
        assignee="alice",
        priority="high",
        blocked=blocked,
    )


def _make_git_mcp(prs: list[PR] | None = None) -> AsyncMock:
    git = AsyncMock()
    git.get_pull_requests = AsyncMock(return_value=prs or [])
    return git


def _make_jira_mcp(tickets: list[Ticket] | None = None) -> AsyncMock:
    jira = AsyncMock()
    jira.get_assigned_tasks = AsyncMock(return_value=tickets or [])
    return jira


def _make_slack_mcp(should_fail: bool = False) -> AsyncMock:
    slack = AsyncMock()
    if should_fail:
        slack.post_message = AsyncMock(side_effect=Exception("Slack down"))
    else:
        slack.post_message = AsyncMock(return_value=True)
    return slack


# ---------------------------------------------------------------------------
# Tests — Stale PR detection
# ---------------------------------------------------------------------------

class TestStalePRDetection:
    """Stale PR detection (>2 days since last update)."""

    def test_pr_updated_3_days_ago_is_stale(self):
        prs = [_make_pr("PR-1", updated_days_ago=3)]
        state = {"user_id": "alice"}
        result = asyncio.run(Insight_Agent(
            state, git_mcp=_make_git_mcp(prs), now=NOW,
        ))
        alerts = result["insight_alerts"]
        stale = [a for a in alerts if a.type == InsightType.STALE_PR]
        assert len(stale) == 1
        assert "PR-1" in stale[0].affected_items

    def test_pr_updated_1_day_ago_is_not_stale(self):
        prs = [_make_pr("PR-2", updated_days_ago=1)]
        state = {"user_id": "alice"}
        result = asyncio.run(Insight_Agent(
            state, git_mcp=_make_git_mcp(prs), now=NOW,
        ))
        alerts = result["insight_alerts"]
        stale = [a for a in alerts if a.type == InsightType.STALE_PR]
        assert len(stale) == 0

    def test_closed_pr_is_not_flagged(self):
        prs = [_make_pr("PR-3", updated_days_ago=5, state="closed")]
        state = {"user_id": "alice"}
        result = asyncio.run(Insight_Agent(
            state, git_mcp=_make_git_mcp(prs), now=NOW,
        ))
        alerts = result["insight_alerts"]
        stale = [a for a in alerts if a.type == InsightType.STALE_PR]
        assert len(stale) == 0

    def test_multiple_stale_prs(self):
        prs = [
            _make_pr("PR-A", updated_days_ago=3),
            _make_pr("PR-B", updated_days_ago=5),
            _make_pr("PR-C", updated_days_ago=1),
        ]
        state = {"user_id": "alice"}
        result = asyncio.run(Insight_Agent(
            state, git_mcp=_make_git_mcp(prs), now=NOW,
        ))
        stale = [a for a in result["insight_alerts"] if a.type == InsightType.STALE_PR]
        assert len(stale) == 2


# ---------------------------------------------------------------------------
# Tests — Blocked ticket detection
# ---------------------------------------------------------------------------

class TestBlockedTicketDetection:
    """Blocked ticket detection (>3 days blocked)."""

    def test_blocked_ticket_is_detected(self):
        tickets = [_make_ticket("WORK-1", blocked=True)]
        state = {"user_id": "alice"}
        result = asyncio.run(Insight_Agent(
            state, jira_mcp=_make_jira_mcp(tickets), now=NOW,
        ))
        blocked = [a for a in result["insight_alerts"] if a.type == InsightType.BLOCKED_TICKET]
        assert len(blocked) == 1
        assert "WORK-1" in blocked[0].affected_items

    def test_ticket_with_blocked_status_is_detected(self):
        tickets = [_make_ticket("WORK-2", status="blocked")]
        state = {"user_id": "alice"}
        result = asyncio.run(Insight_Agent(
            state, jira_mcp=_make_jira_mcp(tickets), now=NOW,
        ))
        blocked = [a for a in result["insight_alerts"] if a.type == InsightType.BLOCKED_TICKET]
        assert len(blocked) == 1

    def test_non_blocked_ticket_is_not_flagged(self):
        tickets = [_make_ticket("WORK-3", blocked=False, status="open")]
        state = {"user_id": "alice"}
        result = asyncio.run(Insight_Agent(
            state, jira_mcp=_make_jira_mcp(tickets), now=NOW,
        ))
        blocked = [a for a in result["insight_alerts"] if a.type == InsightType.BLOCKED_TICKET]
        assert len(blocked) == 0


# ---------------------------------------------------------------------------
# Tests — InsightAlert generation
# ---------------------------------------------------------------------------

class TestInsightAlertGeneration:
    """InsightAlert generation with correct types and fields."""

    def test_alert_has_correct_type_for_stale_pr(self):
        prs = [_make_pr("PR-1", updated_days_ago=3)]
        state = {"user_id": "alice"}
        result = asyncio.run(Insight_Agent(
            state, git_mcp=_make_git_mcp(prs), now=NOW,
        ))
        alert = result["insight_alerts"][0]
        assert alert.type == InsightType.STALE_PR

    def test_alert_has_correct_type_for_blocked_ticket(self):
        tickets = [_make_ticket("WORK-1", blocked=True)]
        state = {"user_id": "alice"}
        result = asyncio.run(Insight_Agent(
            state, jira_mcp=_make_jira_mcp(tickets), now=NOW,
        ))
        alert = result["insight_alerts"][0]
        assert alert.type == InsightType.BLOCKED_TICKET

    def test_alert_has_unique_id(self):
        prs = [_make_pr("PR-1", updated_days_ago=3), _make_pr("PR-2", updated_days_ago=4)]
        state = {"user_id": "alice"}
        result = asyncio.run(Insight_Agent(
            state, git_mcp=_make_git_mcp(prs), now=NOW,
        ))
        ids = [a.id for a in result["insight_alerts"]]
        assert len(ids) == len(set(ids))

    def test_alert_status_is_active_by_default(self):
        prs = [_make_pr("PR-1", updated_days_ago=3)]
        state = {"user_id": "alice"}
        result = asyncio.run(Insight_Agent(
            state, git_mcp=_make_git_mcp(prs), now=NOW,
        ))
        for alert in result["insight_alerts"]:
            assert alert.status == AlertStatus.ACTIVE

    def test_alert_has_affected_items(self):
        prs = [_make_pr("PR-1", updated_days_ago=3)]
        state = {"user_id": "alice"}
        result = asyncio.run(Insight_Agent(
            state, git_mcp=_make_git_mcp(prs), now=NOW,
        ))
        assert len(result["insight_alerts"][0].affected_items) > 0

    def test_alert_has_suggested_action(self):
        prs = [_make_pr("PR-1", updated_days_ago=3)]
        state = {"user_id": "alice"}
        result = asyncio.run(Insight_Agent(
            state, git_mcp=_make_git_mcp(prs), now=NOW,
        ))
        assert result["insight_alerts"][0].suggested_action != ""

    def test_no_alerts_when_no_issues(self):
        prs = [_make_pr("PR-1", updated_days_ago=1)]
        tickets = [_make_ticket("WORK-1", blocked=False)]
        state = {"user_id": "alice"}
        result = asyncio.run(Insight_Agent(
            state,
            git_mcp=_make_git_mcp(prs),
            jira_mcp=_make_jira_mcp(tickets),
            now=NOW,
        ))
        assert len(result["insight_alerts"]) == 0


# ---------------------------------------------------------------------------
# Tests — Slack notification
# ---------------------------------------------------------------------------

class TestSlackNotification:
    """Slack notification called for each alert."""

    def test_slack_called_for_each_alert(self):
        prs = [_make_pr("PR-1", updated_days_ago=3), _make_pr("PR-2", updated_days_ago=4)]
        slack = _make_slack_mcp()
        state = {"user_id": "alice"}
        asyncio.run(Insight_Agent(
            state, git_mcp=_make_git_mcp(prs), slack_mcp=slack, now=NOW,
        ))
        assert slack.post_message.call_count == 2

    def test_slack_message_references_alert_type(self):
        prs = [_make_pr("PR-1", updated_days_ago=3)]
        slack = _make_slack_mcp()
        state = {"user_id": "alice"}
        asyncio.run(Insight_Agent(
            state, git_mcp=_make_git_mcp(prs), slack_mcp=slack, now=NOW,
        ))
        call_args = slack.post_message.call_args
        assert "stale_pr" in call_args.kwargs.get("text", call_args[1].get("text", ""))

    def test_slack_message_references_affected_items(self):
        prs = [_make_pr("PR-1", updated_days_ago=3)]
        slack = _make_slack_mcp()
        state = {"user_id": "alice"}
        asyncio.run(Insight_Agent(
            state, git_mcp=_make_git_mcp(prs), slack_mcp=slack, now=NOW,
        ))
        call_args = slack.post_message.call_args
        text = call_args.kwargs.get("text", call_args[1].get("text", ""))
        assert "PR-1" in text

    def test_slack_failure_does_not_crash(self):
        prs = [_make_pr("PR-1", updated_days_ago=3)]
        slack = _make_slack_mcp(should_fail=True)
        state = {"user_id": "alice"}
        result = asyncio.run(Insight_Agent(
            state, git_mcp=_make_git_mcp(prs), slack_mcp=slack, now=NOW,
        ))
        # Agent should still return alerts even if Slack fails
        assert len(result["insight_alerts"]) == 1

    def test_no_slack_call_when_no_alerts(self):
        prs = [_make_pr("PR-1", updated_days_ago=1)]
        slack = _make_slack_mcp()
        state = {"user_id": "alice"}
        asyncio.run(Insight_Agent(
            state, git_mcp=_make_git_mcp(prs), slack_mcp=slack, now=NOW,
        ))
        slack.post_message.assert_not_called()


# ---------------------------------------------------------------------------
# Tests — State handling
# ---------------------------------------------------------------------------

class TestInsightAgentState:
    """State is correctly updated."""

    def test_returns_updated_state_with_insight_alerts(self):
        state = {"user_id": "alice", "request_type": "insight"}
        result = asyncio.run(Insight_Agent(state, now=NOW))
        assert "insight_alerts" in result
        assert result["request_type"] == "insight"

    def test_git_mcp_failure_does_not_crash(self):
        git = AsyncMock()
        git.get_pull_requests = AsyncMock(side_effect=ConnectionError("down"))
        state = {"user_id": "alice"}
        result = asyncio.run(Insight_Agent(state, git_mcp=git, now=NOW))
        assert "insight_alerts" in result

    def test_jira_mcp_failure_does_not_crash(self):
        jira = AsyncMock()
        jira.get_assigned_tasks = AsyncMock(side_effect=TimeoutError("timeout"))
        state = {"user_id": "alice"}
        result = asyncio.run(Insight_Agent(state, jira_mcp=jira, now=NOW))
        assert "insight_alerts" in result
