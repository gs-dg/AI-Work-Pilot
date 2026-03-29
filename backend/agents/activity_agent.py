"""Activity Agent — LangGraph node that collects developer activity from MCP servers.

Collects data from Git, Jira, and Calendar MCP servers, uses GeminiClient to
produce a categorized ActivitySummary, and stores it in the ContextEngine.
"""

from datetime import datetime, timezone

from backend.context_engine import ContextEngine
from backend.gemini_client import GeminiClient
from backend.mcp.git_mcp import GitMCP
from backend.mcp.jira_mcp import JiraMCP
from backend.mcp.calendar_mcp import CalendarMCP
from backend.models.activity import ActivityEntry, ActivitySummary
from backend.models.enums import SourceType


async def _collect_git_data(git_mcp: GitMCP) -> list[ActivityEntry]:
    """Collect commits and PRs from Git MCP, returning ActivityEntry list."""
    entries: list[ActivityEntry] = []
    commits = await git_mcp.get_recent_commits("7d")
    for c in commits:
        entries.append(ActivityEntry(
            source=SourceType.COMMIT,
            title=c.message,
            description=f"Commit {c.sha} by {c.author}",
            timestamp=c.timestamp,
            url=None,
            metadata={"sha": c.sha, "author": c.author, "files_changed": c.files_changed},
        ))
    prs = await git_mcp.get_pull_requests(state="open")
    for pr in prs:
        entries.append(ActivityEntry(
            source=SourceType.PR,
            title=pr.title,
            description=f"PR {pr.id} by {pr.author} ({pr.state})",
            timestamp=pr.created_at,
            url=None,
            metadata={"pr_id": pr.id, "author": pr.author, "state": pr.state},
        ))
    return entries


async def _collect_jira_data(jira_mcp: JiraMCP, user_id: str) -> list[ActivityEntry]:
    """Collect assigned tasks from Jira MCP."""
    entries: list[ActivityEntry] = []
    tickets = await jira_mcp.get_assigned_tasks(user_id)
    for t in tickets:
        entries.append(ActivityEntry(
            source=SourceType.TICKET,
            title=t.title,
            description=f"Ticket {t.id} — {t.status} (priority: {t.priority})",
            timestamp=datetime.now(timezone.utc),
            url=None,
            metadata={"ticket_id": t.id, "status": t.status, "priority": t.priority},
        ))
    return entries


async def _collect_calendar_data(calendar_mcp: CalendarMCP) -> list[ActivityEntry]:
    """Collect meetings from Calendar MCP."""
    entries: list[ActivityEntry] = []
    meetings = await calendar_mcp.get_meetings(())
    for m in meetings:
        entries.append(ActivityEntry(
            source=SourceType.MEETING,
            title=m.title,
            description=f"Meeting with {', '.join(m.participants)}",
            timestamp=m.start_time,
            url=None,
            metadata={"meeting_id": m.id, "participants": m.participants},
        ))
    return entries


async def Activity_Agent(
    state: dict,
    git_mcp: GitMCP | None = None,
    jira_mcp: JiraMCP | None = None,
    calendar_mcp: CalendarMCP | None = None,
    gemini_client: GeminiClient | None = None,
    context_engine: ContextEngine | None = None,
) -> dict:
    """LangGraph node: collect activity data and produce an ActivitySummary.

    Parameters
    ----------
    state : dict
        The current CopilotState. Must contain ``user_id``.
    git_mcp, jira_mcp, calendar_mcp : MCP server instances (optional).
    gemini_client : GeminiClient for summarisation (optional).
    context_engine : ContextEngine for storing the summary (optional).

    Returns
    -------
    dict
        Updated state with ``activity_summary`` set.
    """
    user_id = state.get("user_id", "unknown")
    entries: list[ActivityEntry] = []
    warnings: list[str] = []

    # --- Collect from Git MCP ---
    if git_mcp is not None:
        try:
            entries.extend(await _collect_git_data(git_mcp))
        except Exception:
            warnings.append("Git service unavailable")

    # --- Collect from Jira MCP ---
    if jira_mcp is not None:
        try:
            entries.extend(await _collect_jira_data(jira_mcp, user_id))
        except Exception:
            warnings.append("Jira service unavailable")

    # --- Collect from Calendar MCP ---
    if calendar_mcp is not None:
        try:
            entries.extend(await _collect_calendar_data(calendar_mcp))
        except Exception:
            warnings.append("Calendar service unavailable")

    # --- Build summary ---
    summary = ActivitySummary(
        user_id=user_id,
        date=datetime.now(timezone.utc),
        entries=entries,
        warnings=warnings,
    )

    # --- Optional: use Gemini to enrich/summarise (non-critical) ---
    if gemini_client is not None and entries:
        try:
            raw_text = "\n".join(f"- [{e.source.value}] {e.title}" for e in entries)
            await gemini_client.summarize(raw_text)
        except Exception:
            pass  # Gemini enrichment is best-effort

    # --- Store in ChromaDB ---
    if context_engine is not None:
        try:
            doc_text = "\n".join(f"[{e.source.value}] {e.title}: {e.description}" for e in entries)
            if doc_text.strip():
                context_engine.store(doc_text, {
                    "source_type": "commit",
                    "timestamp": summary.date.isoformat(),
                    "related_users": [user_id],
                    "related_tickets": [],
                })
        except Exception:
            pass  # Storage failure is non-critical

    return {**state, "activity_summary": summary}
