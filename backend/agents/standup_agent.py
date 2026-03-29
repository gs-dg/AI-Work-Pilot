"""Standup Agent — LangGraph node that generates daily standup reports.

Combines activity data, Jira tickets, meeting action items, and PR data
into a Yesterday/Today/Blockers format using GeminiClient to produce a
StandupReport model.
"""

from datetime import datetime, timezone

from backend.gemini_client import GeminiClient
from backend.models.activity import ActivitySummary
from backend.models.meeting import MeetingIntelligence
from backend.models.mcp import PR, Ticket
from backend.models.standup import StandupReport


def _classify_items(
    activity_summary: ActivitySummary | None,
    meeting_intelligence: MeetingIntelligence | None,
    tickets: list[Ticket] | None,
    prs: list[PR] | None,
) -> tuple[list[str], list[str], list[str]]:
    """Categorise work data into yesterday / today / blockers lists.

    Rules
    -----
    - **yesterday**: completed items from activity summary (tickets with
      status containing "done"/"closed"/"resolved"/"complete", merged PRs).
    - **today**: open tickets (status containing "open"/"in_progress"/
      "in progress"/"to do"/"todo") + upcoming action items from meetings.
    - **blockers**: blocked tickets (``blocked`` flag or status containing
      "blocked") + stale PRs (state "open" and ``updated_at`` older than
      1 day from now).
    """
    yesterday: list[str] = []
    today: list[str] = []
    blockers: list[str] = []

    now = datetime.now(timezone.utc)

    # --- Activity summary entries ---
    if activity_summary is not None:
        for entry in activity_summary.entries:
            meta = entry.metadata or {}
            status = meta.get("status", "").lower()
            state = meta.get("state", "").lower()

            # Completed items → yesterday
            if status in ("done", "closed", "resolved", "complete"):
                yesterday.append(entry.title)
            elif state in ("merged", "closed"):
                yesterday.append(entry.title)
            # Open / in-progress items → today
            elif status in ("open", "in_progress", "in progress", "to do", "todo"):
                today.append(entry.title)
            elif state == "open":
                # Open PRs that are NOT stale go to today; stale ones go to blockers
                # (handled below via the prs list)
                today.append(entry.title)

    # --- Jira tickets ---
    if tickets is not None:
        for t in tickets:
            t_status = t.status.lower()
            if t_status in ("done", "closed", "resolved", "complete"):
                yesterday.append(t.title)
            elif t.blocked or t_status == "blocked":
                blockers.append(t.title)
            elif t_status in ("open", "in_progress", "in progress", "to do", "todo"):
                today.append(t.title)

    # --- PRs ---
    if prs is not None:
        for pr in prs:
            pr_state = pr.state.lower()
            if pr_state in ("merged", "closed"):
                yesterday.append(pr.title)
            elif pr_state == "open":
                age = (now - pr.updated_at).total_seconds()
                if age > 86400:  # >1 day
                    blockers.append(pr.title)
                else:
                    today.append(pr.title)

    # --- Meeting action items → today ---
    if meeting_intelligence is not None:
        for item in meeting_intelligence.action_items:
            if item.description and item.description.strip():
                today.append(item.description)

    return yesterday, today, blockers


async def Standup_Agent(
    state: dict,
    gemini_client: GeminiClient | None = None,
    tickets: list[Ticket] | None = None,
    prs: list[PR] | None = None,
) -> dict:
    """LangGraph node: generate a StandupReport from available work data.

    Parameters
    ----------
    state : dict
        The current CopilotState.  May contain ``activity_summary`` and
        ``meeting_intelligence`` from prior agent runs.
    gemini_client : GeminiClient (optional, reserved for future enrichment).
    tickets : Extra Jira tickets to consider (optional).
    prs : Extra PRs to consider (optional).

    Returns
    -------
    dict
        Updated state with ``standup_report`` set.
    """
    user_id: str = state.get("user_id", "unknown")
    activity_summary: ActivitySummary | None = state.get("activity_summary")
    meeting_intelligence: MeetingIntelligence | None = state.get("meeting_intelligence")

    yesterday, today, blockers = _classify_items(
        activity_summary,
        meeting_intelligence,
        tickets,
        prs,
    )

    report = StandupReport(
        user_id=user_id,
        date=datetime.now(timezone.utc),
        yesterday=yesterday,
        today=today,
        blockers=blockers,
    )

    return {**state, "standup_report": report}
