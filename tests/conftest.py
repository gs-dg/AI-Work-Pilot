"""Shared Hypothesis strategies and pytest fixtures for AI Work Copilot tests."""

from datetime import datetime, timezone

from hypothesis import strategies as st

from backend.models.enums import (
    AlertStatus,
    AuditEventType,
    InsightType,
    SourceType,
)

# --- Primitive strategies ---

safe_text = st.text(
    alphabet=st.characters(whitelist_categories=("L", "N", "P", "Z")),
    min_size=1,
    max_size=100,
)

safe_id = st.text(
    alphabet=st.characters(whitelist_categories=("L", "N")),
    min_size=1,
    max_size=30,
)

safe_url = st.from_regex(r"https://example\.com/[a-z0-9]{1,20}", fullmatch=True)

datetimes = st.datetimes(
    min_value=datetime(2020, 1, 1),
    max_value=datetime(2030, 12, 31),
    timezones=st.just(timezone.utc),
)

source_types = st.sampled_from(list(SourceType))
insight_types = st.sampled_from(list(InsightType))
alert_statuses = st.sampled_from(list(AlertStatus))
audit_event_types = st.sampled_from(list(AuditEventType))
priorities = st.sampled_from(["low", "medium", "high", "critical"])
pr_states = st.sampled_from(["open", "closed", "merged"])
ticket_statuses = st.sampled_from(["open", "in_progress", "done", "blocked"])

# --- Model strategies ---


@st.composite
def activity_entries(draw):
    """Strategy for generating random ActivityEntry dicts."""
    return {
        "source": draw(source_types).value,
        "title": draw(safe_text),
        "description": draw(safe_text),
        "timestamp": draw(datetimes).isoformat(),
        "url": draw(st.one_of(st.none(), safe_url)),
        "metadata": {},
    }


@st.composite
def activity_summaries(draw):
    """Strategy for generating random ActivitySummary dicts."""
    return {
        "user_id": draw(safe_id),
        "date": draw(datetimes).isoformat(),
        "entries": draw(st.lists(activity_entries(), min_size=0, max_size=5)),
        "warnings": draw(st.lists(safe_text, min_size=0, max_size=3)),
    }


@st.composite
def action_items(draw):
    """Strategy for generating random ActionItem dicts."""
    return {
        "description": draw(safe_text),
        "owner": draw(st.one_of(st.none(), safe_text)),
        "deadline": draw(st.one_of(st.none(), datetimes.map(lambda d: d.isoformat()))),
        "jira_ticket_id": draw(st.one_of(st.none(), safe_id)),
    }


@st.composite
def meeting_intelligences(draw):
    """Strategy for generating random MeetingIntelligence dicts."""
    return {
        "transcript_id": draw(safe_id),
        "summary": draw(safe_text),
        "action_items": draw(st.lists(action_items(), min_size=0, max_size=5)),
        "decisions": draw(st.lists(safe_text, min_size=0, max_size=5)),
        "participants": draw(st.lists(safe_text, min_size=0, max_size=5)),
        "meeting_date": draw(st.one_of(st.none(), datetimes.map(lambda d: d.isoformat()))),
    }


@st.composite
def standup_reports(draw):
    """Strategy for generating random StandupReport dicts."""
    return {
        "user_id": draw(safe_id),
        "date": draw(datetimes).isoformat(),
        "yesterday": draw(st.lists(safe_text, min_size=0, max_size=5)),
        "today": draw(st.lists(safe_text, min_size=0, max_size=5)),
        "blockers": draw(st.lists(safe_text, min_size=0, max_size=3)),
    }


@st.composite
def insight_alerts(draw):
    """Strategy for generating random InsightAlert dicts."""
    return {
        "id": draw(safe_id),
        "type": draw(insight_types).value,
        "title": draw(safe_text),
        "description": draw(safe_text),
        "affected_items": draw(st.lists(safe_text, min_size=1, max_size=5)),
        "suggested_action": draw(safe_text),
        "status": draw(alert_statuses).value,
        "created_at": draw(datetimes).isoformat(),
    }


@st.composite
def commits(draw):
    """Strategy for generating random Commit dicts."""
    return {
        "sha": draw(st.text(alphabet="0123456789abcdef", min_size=7, max_size=40)),
        "message": draw(safe_text),
        "author": draw(safe_text),
        "timestamp": draw(datetimes).isoformat(),
        "files_changed": draw(st.lists(safe_text, min_size=0, max_size=5)),
    }


@st.composite
def pull_requests(draw):
    """Strategy for generating random PR dicts."""
    created = draw(datetimes)
    return {
        "id": draw(safe_id),
        "title": draw(safe_text),
        "author": draw(safe_text),
        "state": draw(pr_states),
        "created_at": created.isoformat(),
        "updated_at": created.isoformat(),
        "reviewers": draw(st.lists(safe_text, min_size=0, max_size=3)),
    }


@st.composite
def tickets(draw):
    """Strategy for generating random Ticket dicts."""
    return {
        "id": draw(safe_id),
        "title": draw(safe_text),
        "status": draw(ticket_statuses),
        "assignee": draw(st.one_of(st.none(), safe_text)),
        "priority": draw(priorities),
        "labels": draw(st.lists(safe_text, min_size=0, max_size=3)),
        "blocked": draw(st.booleans()),
    }


@st.composite
def meetings(draw):
    """Strategy for generating random Meeting dicts."""
    start = draw(datetimes)
    return {
        "id": draw(safe_id),
        "title": draw(safe_text),
        "start_time": start.isoformat(),
        "end_time": start.isoformat(),
        "participants": draw(st.lists(safe_text, min_size=0, max_size=5)),
    }


@st.composite
def context_docs(draw):
    """Strategy for generating random ContextDoc dicts."""
    return {
        "id": draw(safe_id),
        "content": draw(safe_text),
        "source_type": draw(source_types).value,
        "timestamp": draw(datetimes).isoformat(),
        "related_users": draw(st.lists(safe_text, min_size=0, max_size=3)),
        "related_tickets": draw(st.lists(safe_text, min_size=0, max_size=3)),
        "similarity_score": draw(st.floats(min_value=0.0, max_value=1.0)),
    }
