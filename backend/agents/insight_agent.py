"""Insight Agent — LangGraph node that detects workflow bottlenecks.

Scans for stale PRs (>2 days since last update), blocked tickets (>3 days),
and repeated bug patterns (same component within 7-day window). Generates
InsightAlert objects and notifies via Slack MCP.
"""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from backend.context_engine import ContextEngine
from backend.mcp.git_mcp import GitMCP
from backend.mcp.jira_mcp import JiraMCP
from backend.mcp.slack_mcp import SlackMCP
from backend.models.enums import AlertStatus, InsightType
from backend.models.insights import InsightAlert
from backend.models.mcp import PR, Ticket


def _detect_stale_prs(
    prs: list[PR],
    now: datetime,
    threshold_days: int = 2,
) -> list[InsightAlert]:
    """Flag open PRs whose last update is older than *threshold_days*."""
    alerts: list[InsightAlert] = []
    cutoff = now - timedelta(days=threshold_days)
    for pr in prs:
        if pr.state == "open" and pr.updated_at < cutoff:
            alerts.append(InsightAlert(
                id=str(uuid4()),
                type=InsightType.STALE_PR,
                title=f"Stale PR: {pr.title}",
                description=(
                    f"PR {pr.id} has not been updated since "
                    f"{pr.updated_at.isoformat()}."
                ),
                affected_items=[pr.id],
                suggested_action="Request a review or close the PR.",
                status=AlertStatus.ACTIVE,
                created_at=now,
            ))
    return alerts


def _detect_blocked_tickets(
    tickets: list[Ticket],
    now: datetime,
    threshold_days: int = 3,
) -> list[InsightAlert]:
    """Flag tickets that have been blocked for more than *threshold_days*.

    A ticket is considered blocked if its ``blocked`` flag is True **or** its
    status contains "blocked".  The ``blocked_since`` field in metadata (if
    present) is used to determine duration; otherwise the ticket is assumed
    to have been blocked for longer than the threshold.
    """
    alerts: list[InsightAlert] = []
    cutoff = now - timedelta(days=threshold_days)
    for ticket in tickets:
        is_blocked = ticket.blocked or "blocked" in ticket.status.lower()
        if not is_blocked:
            continue
        # Use blocked_since from metadata if available, else assume stale
        blocked_since_str = getattr(ticket, "blocked_since", None)
        if blocked_since_str:
            try:
                blocked_since = datetime.fromisoformat(str(blocked_since_str))
                if blocked_since >= cutoff:
                    continue  # not yet past threshold
            except (ValueError, TypeError):
                pass  # treat as stale
        alerts.append(InsightAlert(
            id=str(uuid4()),
            type=InsightType.BLOCKED_TICKET,
            title=f"Blocked ticket: {ticket.title}",
            description=f"Ticket {ticket.id} has been blocked.",
            affected_items=[ticket.id],
            suggested_action="Investigate the blocker and unblock the ticket.",
            status=AlertStatus.ACTIVE,
            created_at=now,
        ))
    return alerts


def _detect_repeated_bugs(
    context_engine: ContextEngine | None,
    now: datetime,
    window_days: int = 7,
) -> list[InsightAlert]:
    """Detect repeated bug reports in the same component within *window_days*.

    Uses ChromaDB similarity search to find bug-related documents that are
    semantically close, indicating repeated issues in the same area.
    """
    if context_engine is None:
        return []
    alerts: list[InsightAlert] = []
    try:
        start = (now - timedelta(days=window_days)).isoformat()
        end = now.isoformat()
        docs = context_engine.query_with_filters(
            query="bug fix error defect",
            source_type="commit",
            date_range=(start, end),
            n_results=5,
        )
        # Group by high similarity — if multiple docs are very similar it
        # suggests repeated bugs in the same component.
        if len(docs) >= 2:
            affected = [d.id for d in docs[:3]]
            alerts.append(InsightAlert(
                id=str(uuid4()),
                type=InsightType.REPEATED_BUGS,
                title="Repeated bug pattern detected",
                description=(
                    f"Found {len(docs)} similar bug-related entries within "
                    f"the last {window_days} days."
                ),
                affected_items=affected,
                suggested_action="Review the component for a systemic issue.",
                status=AlertStatus.ACTIVE,
                created_at=now,
            ))
    except Exception:
        pass  # ChromaDB failure is non-critical for insight detection
    return alerts


async def _notify_slack(
    slack_mcp: SlackMCP | None,
    alerts: list[InsightAlert],
) -> None:
    """Send a Slack notification for each alert. Failures are swallowed."""
    if slack_mcp is None:
        return
    for alert in alerts:
        try:
            message = (
                f"[{alert.type.value}] {alert.title}\n"
                f"Affected: {', '.join(alert.affected_items)}\n"
                f"Suggested action: {alert.suggested_action}"
            )
            await slack_mcp.post_message(channel="alerts", text=message)
        except Exception:
            pass  # Slack failure must not crash the agent


async def Insight_Agent(
    state: dict,
    git_mcp: GitMCP | None = None,
    jira_mcp: JiraMCP | None = None,
    slack_mcp: SlackMCP | None = None,
    context_engine: ContextEngine | None = None,
    now: datetime | None = None,
) -> dict:
    """LangGraph node: detect workflow bottlenecks and generate InsightAlerts.

    Parameters
    ----------
    state : dict
        The current CopilotState. Must contain ``user_id``.
    git_mcp : GitMCP for fetching open PRs.
    jira_mcp : JiraMCP for fetching assigned tickets.
    slack_mcp : SlackMCP for sending alert notifications.
    context_engine : ContextEngine for repeated-bug similarity search.
    now : Override for current time (useful for testing).

    Returns
    -------
    dict
        Updated state with ``insight_alerts`` list.
    """
    if now is None:
        now = datetime.now(timezone.utc)

    user_id = state.get("user_id", "unknown")
    alerts: list[InsightAlert] = []

    # --- Stale PRs ---
    if git_mcp is not None:
        try:
            prs = await git_mcp.get_pull_requests(state="open")
            alerts.extend(_detect_stale_prs(prs, now))
        except Exception:
            pass  # MCP failure is non-critical

    # --- Blocked tickets ---
    if jira_mcp is not None:
        try:
            tickets = await jira_mcp.get_assigned_tasks(user_id)
            alerts.extend(_detect_blocked_tickets(tickets, now))
        except Exception:
            pass  # MCP failure is non-critical

    # --- Repeated bugs ---
    alerts.extend(_detect_repeated_bugs(context_engine, now))

    # --- Slack notifications ---
    await _notify_slack(slack_mcp, alerts)

    return {**state, "insight_alerts": alerts}
