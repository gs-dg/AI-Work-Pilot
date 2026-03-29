"""Unit tests for MCP servers (base, Git, Jira, Slack, Calendar).

Covers interface compliance, authentication error messages, retry behavior,
and correct dispatch/return values for each MCP server implementation.
All HTTP calls are mocked via httpx.MockTransport — no real network requests.
"""

import asyncio
import json
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi import HTTPException

from backend.mcp.base import MCPServer
from backend.mcp.calendar_mcp import CalendarMCP
from backend.mcp.git_mcp import GitMCP
from backend.mcp.jira_mcp import JiraMCP
from backend.mcp.slack_mcp import SlackMCP
from backend.models.mcp import Commit, Meeting, Message, PR, Ticket, TicketCreate


# ===================================================================
# Mock HTTP response helpers
# ===================================================================

def _github_commits_response():
    return [
        {
            "sha": "a1b2c3d4e5f6",
            "commit": {
                "message": "fix: resolve race condition in websocket handler",
                "author": {"name": "alice", "date": "2025-01-15T10:30:00Z"},
            },
            "files": [{"filename": "backend/ws/handler.py"}, {"filename": "tests/test_ws.py"}],
        },
        {
            "sha": "e4f5g6h7i8j9",
            "commit": {
                "message": "feat: add pagination to activity feed endpoint",
                "author": {"name": "bob", "date": "2025-01-15T14:15:00Z"},
            },
            "files": [{"filename": "backend/api/activity.py"}],
        },
    ]


def _github_prs_response(state="open"):
    prs = [
        {
            "number": 142, "title": "Add retry logic", "user": {"login": "alice"},
            "state": "open", "created_at": "2025-01-13T08:00:00Z",
            "updated_at": "2025-01-14T16:00:00Z", "requested_reviewers": [{"login": "bob"}],
        },
        {
            "number": 135, "title": "Fix edge case", "user": {"login": "carol"},
            "state": "closed", "created_at": "2025-01-10T15:00:00Z",
            "updated_at": "2025-01-11T12:00:00Z", "requested_reviewers": [],
        },
    ]
    return [p for p in prs if p["state"] == state] if state != "all" else prs


def _github_diff_response():
    return (
        "diff --git a/backend/ws/handler.py b/backend/ws/handler.py\n"
        "--- a/backend/ws/handler.py\n"
        "+++ b/backend/ws/handler.py\n"
        "@@ -42,7 +42,9 @@\n"
        "-        await self._send(data)\n"
        "+        async with self._lock:\n"
        "+            await self._send(data)\n"
    )


def _jira_search_response():
    return {
        "issues": [
            {
                "key": "WORK-1024",
                "fields": {
                    "summary": "Implement retry logic",
                    "status": {"name": "In_Progress"},
                    "assignee": {"displayName": "alice"},
                    "priority": {"name": "High"},
                    "labels": ["backend"],
                },
            },
            {
                "key": "WORK-1026",
                "fields": {
                    "summary": "Investigate CI",
                    "status": {"name": "Blocked"},
                    "assignee": {"displayName": "alice"},
                    "priority": {"name": "High"},
                    "labels": ["devops"],
                },
            },
        ]
    }


def _jira_create_response():
    return {"id": "10001", "key": "WORK-9999", "self": "https://test.atlassian.net/rest/api/3/issue/10001"}


def _jira_issue_response(key="WORK-1024", status="done"):
    return {
        "key": key,
        "fields": {
            "summary": "Implement retry logic",
            "status": {"name": status.capitalize()},
            "assignee": {"displayName": "alice"},
            "priority": {"name": "High"},
            "labels": ["backend"],
        },
    }


def _slack_ok_response(extra=None):
    resp = {"ok": True}
    if extra:
        resp.update(extra)
    return resp


def _slack_messages_response(channel):
    return {
        "ok": True,
        "messages": [
            {"ts": "1705312800.000", "user": "alice", "text": "Deploying to staging.", "channel": channel},
            {"ts": "1705313700.000", "user": "bob", "text": "PR ready for review.", "channel": channel},
        ],
    }


def _calendar_events_response():
    return {
        "items": [
            {
                "id": "mtg-301", "summary": "Sprint Planning",
                "start": {"dateTime": "2025-01-15T10:00:00Z"},
                "end": {"dateTime": "2025-01-15T11:00:00Z"},
                "attendees": [{"email": "alice@co.com"}, {"email": "bob@co.com"}],
            },
        ]
    }


def _calendar_event_with_description(meeting_id):
    return {
        "id": meeting_id, "summary": "Sprint Planning",
        "start": {"dateTime": "2025-01-15T10:00:00Z"},
        "end": {"dateTime": "2025-01-15T11:00:00Z"},
        "description": "Alice: Let's review the sprint backlog.\nBob: I can pick up WORK-1024.",
        "attendees": [{"email": "alice@co.com"}],
    }


def _calendar_event_no_description(meeting_id):
    return {
        "id": meeting_id, "summary": "Quick Sync",
        "start": {"dateTime": "2025-01-15T10:00:00Z"},
        "end": {"dateTime": "2025-01-15T11:00:00Z"},
        "attendees": [],
    }


# ===================================================================
# Mock httpx transport builders
# ===================================================================

def _make_github_transport():
    """Return an httpx.MockTransport that handles GitHub API routes."""
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if "/commits" in path and "diff" in request.headers.get("accept", ""):
            return httpx.Response(200, text=_github_diff_response())
        if path.endswith("/commits"):
            return httpx.Response(200, json=_github_commits_response())
        if "/pulls" in path:
            state = dict(request.url.params).get("state", "open")
            return httpx.Response(200, json=_github_prs_response(state))
        if "/commits/" in path:
            return httpx.Response(200, text=_github_diff_response())
        return httpx.Response(404, json={"message": "Not Found"})
    return httpx.MockTransport(handler)


def _make_jira_transport():
    """Return an httpx.MockTransport that handles Jira API routes."""
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if "/search" in path:
            return httpx.Response(200, json=_jira_search_response())
        if request.method == "POST" and "/issue" in path:
            return httpx.Response(201, json=_jira_create_response())
        if request.method == "PUT" and "/issue/" in path:
            return httpx.Response(204)
        if request.method == "GET" and "/issue/" in path:
            key = path.split("/")[-1]
            return httpx.Response(200, json=_jira_issue_response(key, "done"))
        return httpx.Response(404, json={"message": "Not Found"})
    return httpx.MockTransport(handler)


def _make_slack_transport():
    """Return an httpx.MockTransport that handles Slack Web API routes."""
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if "chat.postMessage" in path:
            return httpx.Response(200, json=_slack_ok_response())
        if "conversations.open" in path:
            return httpx.Response(200, json=_slack_ok_response({"channel": {"id": "D123"}}))
        if "conversations.history" in path:
            channel = dict(request.url.params).get("channel", "#dev")
            return httpx.Response(200, json=_slack_messages_response(channel))
        return httpx.Response(404, json={"ok": False, "error": "unknown_method"})
    return httpx.MockTransport(handler)


def _make_calendar_transport():
    """Return an httpx.MockTransport that handles Google Calendar API routes."""
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if "/events" in path and not path.rstrip("/").split("/")[-1].startswith("mtg"):
            return httpx.Response(200, json=_calendar_events_response())
        if "/events/" in path:
            meeting_id = path.rstrip("/").split("/")[-1]
            if meeting_id == "mtg-301":
                return httpx.Response(200, json=_calendar_event_with_description(meeting_id))
            return httpx.Response(200, json=_calendar_event_no_description(meeting_id))
        return httpx.Response(404, json={"error": "Not Found"})
    return httpx.MockTransport(handler)


def _mock_github_client():
    return httpx.AsyncClient(
        transport=_make_github_transport(),
        base_url="https://api.github.com",
        headers={"Authorization": "Bearer gh-tok", "Accept": "application/vnd.github+json"},
    )


def _mock_jira_client():
    return httpx.AsyncClient(
        transport=_make_jira_transport(),
        base_url="https://test.atlassian.net",
        headers={"Authorization": "Basic dGVzdEBjby5jb206amlyYS10b2s=", "Content-Type": "application/json"},
    )


def _mock_slack_client():
    return httpx.AsyncClient(
        transport=_make_slack_transport(),
        base_url="https://slack.com/api",
        headers={"Authorization": "Bearer slack-tok"},
    )


def _mock_calendar_client():
    return httpx.AsyncClient(
        transport=_make_calendar_transport(),
        base_url="https://www.googleapis.com/calendar/v3",
        headers={"Authorization": "Bearer cal-tok"},
    )


# ===================================================================
# 1. Base MCPServer
# ===================================================================
class TestBaseMCPServer:
    """Tests for the base MCPServer class."""

    def test_authenticate_no_credentials_raises_401(self):
        server = MCPServer(credentials=None)
        with pytest.raises(HTTPException) as exc_info:
            asyncio.run(server.authenticate())
        assert exc_info.value.status_code == 401
        assert "MCPServer" in exc_info.value.detail

    def test_authenticate_empty_credentials_raises_401(self):
        server = MCPServer(credentials={})
        with pytest.raises(HTTPException) as exc_info:
            asyncio.run(server.authenticate())
        assert exc_info.value.status_code == 401

    def test_authenticate_valid_credentials_sets_authenticated(self):
        server = MCPServer(credentials={"api_key": "test-key"})
        result = asyncio.run(server.authenticate())
        assert result is True
        assert server.authenticated is True

    def test_call_raises_not_implemented(self):
        server = MCPServer(credentials={"api_key": "k"})
        with pytest.raises(NotImplementedError):
            asyncio.run(server.call("any_method", {}))

    def test_service_name_returns_class_name(self):
        server = MCPServer()
        assert server.service_name == "MCPServer"

    def test_service_name_returns_subclass_name(self):
        server = GitMCP()
        assert server.service_name == "GitMCP"

    # -- retry behaviour ---------------------------------------------------

    def test_call_with_retry_retries_on_connection_error(self):
        server = MCPServer(credentials={"k": "v"})
        asyncio.run(server.authenticate())

        call_count = 0

        async def _failing_call(method, params):
            nonlocal call_count
            call_count += 1
            raise ConnectionError("connection refused")

        server.call = _failing_call
        with pytest.raises(ConnectionError):
            asyncio.run(server.call_with_retry("m", {}))
        assert call_count == 2

    def test_call_with_retry_retries_on_timeout_error(self):
        server = MCPServer(credentials={"k": "v"})
        asyncio.run(server.authenticate())

        call_count = 0

        async def _failing_call(method, params):
            nonlocal call_count
            call_count += 1
            raise TimeoutError("timed out")

        server.call = _failing_call
        with pytest.raises(TimeoutError):
            asyncio.run(server.call_with_retry("m", {}))
        assert call_count == 2

    def test_call_with_retry_does_not_retry_non_transient(self):
        server = MCPServer(credentials={"k": "v"})
        asyncio.run(server.authenticate())

        call_count = 0

        async def _failing_call(method, params):
            nonlocal call_count
            call_count += 1
            raise ValueError("bad input")

        server.call = _failing_call
        with pytest.raises(ValueError):
            asyncio.run(server.call_with_retry("m", {}))
        assert call_count == 1

    def test_call_with_retry_succeeds_on_second_attempt(self):
        server = MCPServer(credentials={"k": "v"})
        asyncio.run(server.authenticate())

        call_count = 0

        async def _flaky_call(method, params):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise ConnectionError("transient")
            return {"ok": True}

        server.call = _flaky_call
        result = asyncio.run(server.call_with_retry("m", {}))
        assert result == {"ok": True}
        assert call_count == 2


# ===================================================================
# 2. GitMCP
# ===================================================================
class TestGitMCP:
    """Tests for the GitMCP server."""

    @pytest.fixture()
    def authed_git(self):
        server = GitMCP(
            credentials={"api_key": "gh-tok", "base_url": "https://api.github.com/repos/owner/repo"},
            http_client=_mock_github_client(),
        )
        asyncio.run(server.authenticate())
        return server

    @pytest.fixture()
    def unauthed_git(self):
        return GitMCP(credentials={"token": "gh-tok"})

    def test_get_recent_commits_returns_commit_list(self, authed_git):
        commits = asyncio.run(authed_git.get_recent_commits("2025-01-01"))
        assert isinstance(commits, list)
        assert len(commits) > 0
        assert all(isinstance(c, Commit) for c in commits)

    def test_get_pull_requests_filters_by_state(self, authed_git):
        open_prs = asyncio.run(authed_git.get_pull_requests(state="open"))
        assert all(pr.state == "open" for pr in open_prs)

        closed_prs = asyncio.run(authed_git.get_pull_requests(state="closed"))
        assert all(pr.state == "closed" for pr in closed_prs)

    def test_get_commit_diff_returns_string(self, authed_git):
        diff = asyncio.run(authed_git.get_commit_diff("a1b2c3d"))
        assert isinstance(diff, str)
        assert "diff" in diff

    def test_call_dispatches_get_recent_commits(self, authed_git):
        result = asyncio.run(authed_git.call("get_recent_commits", {"since": "2025-01-01"}))
        assert "commits" in result
        assert isinstance(result["commits"], list)

    def test_call_dispatches_get_pull_requests(self, authed_git):
        result = asyncio.run(authed_git.call("get_pull_requests", {"state": "open"}))
        assert "pull_requests" in result

    def test_call_dispatches_get_commit_diff(self, authed_git):
        result = asyncio.run(authed_git.call("get_commit_diff", {"commit_sha": "abc123"}))
        assert "diff" in result

    def test_get_recent_commits_unauthed_raises_401(self, unauthed_git):
        with pytest.raises(HTTPException) as exc_info:
            asyncio.run(unauthed_git.get_recent_commits("2025-01-01"))
        assert exc_info.value.status_code == 401
        assert "GitMCP" in exc_info.value.detail

    def test_get_pull_requests_unauthed_raises_401(self, unauthed_git):
        with pytest.raises(HTTPException) as exc_info:
            asyncio.run(unauthed_git.get_pull_requests())
        assert exc_info.value.status_code == 401

    def test_get_commit_diff_unauthed_raises_401(self, unauthed_git):
        with pytest.raises(HTTPException) as exc_info:
            asyncio.run(unauthed_git.get_commit_diff("abc"))
        assert exc_info.value.status_code == 401

    def test_call_unauthed_raises_401(self, unauthed_git):
        with pytest.raises(HTTPException) as exc_info:
            asyncio.run(unauthed_git.call("get_recent_commits", {}))
        assert exc_info.value.status_code == 401


# ===================================================================
# 3. JiraMCP
# ===================================================================
class TestJiraMCP:
    """Tests for the JiraMCP server."""

    @pytest.fixture()
    def authed_jira(self):
        server = JiraMCP(
            credentials={"api_key": "jira-tok", "email": "test@co.com", "base_url": "https://test.atlassian.net"},
            http_client=_mock_jira_client(),
        )
        asyncio.run(server.authenticate())
        return server

    @pytest.fixture()
    def unauthed_jira(self):
        return JiraMCP(credentials={"token": "jira-tok"})

    def test_create_ticket_returns_ticket(self, authed_jira):
        tc = TicketCreate(
            title="Test ticket",
            description="A test",
            assignee="alice",
            priority="high",
        )
        ticket = asyncio.run(authed_jira.create_ticket(tc))
        assert isinstance(ticket, Ticket)
        assert ticket.title == "Test ticket"
        assert ticket.assignee == "alice"
        assert ticket.priority == "high"
        assert ticket.status == "open"
        assert ticket.id.startswith("WORK-")

    def test_update_ticket_returns_updated_ticket(self, authed_jira):
        ticket = asyncio.run(
            authed_jira.update_ticket("WORK-1024", {"status": "done"})
        )
        assert isinstance(ticket, Ticket)
        assert ticket.id == "WORK-1024"

    def test_get_assigned_tasks_filters_by_user(self, authed_jira):
        alice_tasks = asyncio.run(authed_jira.get_assigned_tasks("alice"))
        assert all(t.assignee == "alice" for t in alice_tasks)
        assert len(alice_tasks) > 0

    def test_create_ticket_unauthed_raises_401(self, unauthed_jira):
        tc = TicketCreate(title="T", description="D")
        with pytest.raises(HTTPException) as exc_info:
            asyncio.run(unauthed_jira.create_ticket(tc))
        assert exc_info.value.status_code == 401
        assert "JiraMCP" in exc_info.value.detail

    def test_update_ticket_unauthed_raises_401(self, unauthed_jira):
        with pytest.raises(HTTPException) as exc_info:
            asyncio.run(unauthed_jira.update_ticket("WORK-1", {}))
        assert exc_info.value.status_code == 401

    def test_get_assigned_tasks_unauthed_raises_401(self, unauthed_jira):
        with pytest.raises(HTTPException) as exc_info:
            asyncio.run(unauthed_jira.get_assigned_tasks("alice"))
        assert exc_info.value.status_code == 401

    def test_call_unauthed_raises_401(self, unauthed_jira):
        with pytest.raises(HTTPException) as exc_info:
            asyncio.run(unauthed_jira.call("get_assigned_tasks", {"user": "alice"}))
        assert exc_info.value.status_code == 401


# ===================================================================
# 4. SlackMCP
# ===================================================================
class TestSlackMCP:
    """Tests for the SlackMCP server."""

    @pytest.fixture()
    def authed_slack(self):
        server = SlackMCP(
            credentials={"api_key": "slack-tok"},
            http_client=_mock_slack_client(),
        )
        asyncio.run(server.authenticate())
        return server

    @pytest.fixture()
    def unauthed_slack(self):
        return SlackMCP(credentials={"token": "slack-tok"})

    def test_post_message_returns_true(self, authed_slack):
        result = asyncio.run(authed_slack.post_message("#general", "hello"))
        assert result is True

    def test_send_dm_returns_true(self, authed_slack):
        result = asyncio.run(authed_slack.send_dm("alice", "hi"))
        assert result is True

    def test_get_channel_messages_returns_message_list(self, authed_slack):
        messages = asyncio.run(authed_slack.get_channel_messages("#dev"))
        assert isinstance(messages, list)
        assert len(messages) > 0
        assert all(isinstance(m, Message) for m in messages)

    def test_post_message_unauthed_raises_401(self, unauthed_slack):
        with pytest.raises(HTTPException) as exc_info:
            asyncio.run(unauthed_slack.post_message("#general", "hi"))
        assert exc_info.value.status_code == 401
        assert "SlackMCP" in exc_info.value.detail

    def test_send_dm_unauthed_raises_401(self, unauthed_slack):
        with pytest.raises(HTTPException) as exc_info:
            asyncio.run(unauthed_slack.send_dm("alice", "hi"))
        assert exc_info.value.status_code == 401

    def test_get_channel_messages_unauthed_raises_401(self, unauthed_slack):
        with pytest.raises(HTTPException) as exc_info:
            asyncio.run(unauthed_slack.get_channel_messages("#dev"))
        assert exc_info.value.status_code == 401

    def test_call_unauthed_raises_401(self, unauthed_slack):
        with pytest.raises(HTTPException) as exc_info:
            asyncio.run(unauthed_slack.call("post_message", {"channel": "#g", "text": "x"}))
        assert exc_info.value.status_code == 401


# ===================================================================
# 5. CalendarMCP
# ===================================================================
class TestCalendarMCP:
    """Tests for the CalendarMCP server."""

    @pytest.fixture()
    def authed_cal(self):
        server = CalendarMCP(
            credentials={"api_key": "cal-tok"},
            http_client=_mock_calendar_client(),
        )
        asyncio.run(server.authenticate())
        return server

    @pytest.fixture()
    def unauthed_cal(self):
        return CalendarMCP(credentials={"token": "cal-tok"})

    def test_get_meetings_returns_meeting_list(self, authed_cal):
        meetings = asyncio.run(authed_cal.get_meetings(("2025-01-01", "2025-01-31")))
        assert isinstance(meetings, list)
        assert len(meetings) > 0
        assert all(isinstance(m, Meeting) for m in meetings)

    def test_get_meeting_transcripts_returns_string(self, authed_cal):
        transcript = asyncio.run(authed_cal.get_meeting_transcripts("mtg-301"))
        assert isinstance(transcript, str)
        assert len(transcript) > 0

    def test_get_meeting_transcripts_unknown_id_returns_fallback(self, authed_cal):
        transcript = asyncio.run(authed_cal.get_meeting_transcripts("unknown-id"))
        assert "No transcript available" in transcript or "unknown-id" in transcript

    def test_get_meetings_unauthed_raises_401(self, unauthed_cal):
        with pytest.raises(HTTPException) as exc_info:
            asyncio.run(unauthed_cal.get_meetings(()))
        assert exc_info.value.status_code == 401
        assert "CalendarMCP" in exc_info.value.detail

    def test_get_meeting_transcripts_unauthed_raises_401(self, unauthed_cal):
        with pytest.raises(HTTPException) as exc_info:
            asyncio.run(unauthed_cal.get_meeting_transcripts("mtg-301"))
        assert exc_info.value.status_code == 401

    def test_call_unauthed_raises_401(self, unauthed_cal):
        with pytest.raises(HTTPException) as exc_info:
            asyncio.run(unauthed_cal.call("get_meetings", {"date_range": []}))
        assert exc_info.value.status_code == 401
