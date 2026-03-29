"""Property-based tests for MCP server layer.

Covers:
- Property 12: MCP authentication error identification — error messages contain service name
- Property 13: MCP transient failure retry — exactly one retry on transient errors
"""

import asyncio
from unittest.mock import AsyncMock

from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st

from fastapi import HTTPException

from backend.mcp.base import MCPServer
from backend.mcp.git_mcp import GitMCP
from backend.mcp.jira_mcp import JiraMCP
from backend.mcp.slack_mcp import SlackMCP
from backend.mcp.calendar_mcp import CalendarMCP


_PBT_SETTINGS = settings(
    max_examples=10,
    suppress_health_check=[HealthCheck.too_slow],
    deadline=None,
)

# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

_mcp_class = st.sampled_from([GitMCP, JiraMCP, SlackMCP, CalendarMCP])

_invalid_credentials = st.sampled_from([None, {}])

_transient_error = st.sampled_from([
    ConnectionError("connection refused"),
    TimeoutError("request timed out"),
    Exception("502 Bad Gateway"),
    Exception("503 Service Unavailable"),
    Exception("500 Internal Server Error"),
    Exception("504 Gateway Timeout"),
])


# ===================================================================
# Property 12: MCP authentication error identification
# Feature: ai-work-copilot, Property 12: MCP authentication error identification
# ===================================================================


class TestMCPAuthErrorIdentificationProperty:
    """For any MCP server with missing or invalid credentials, the returned
    error message must contain the name of the specific service."""

    @given(mcp_cls=_mcp_class, creds=_invalid_credentials)
    @_PBT_SETTINGS
    def test_auth_error_contains_service_name(self, mcp_cls, creds):
        """**Validates: Requirements 6.5**

        For any MCP server with missing or invalid credentials, calling
        authenticate() must raise an HTTPException whose detail contains
        the service name (class name).
        """
        server = mcp_cls(credentials=creds)
        expected_name = mcp_cls.__name__

        with __import__("pytest").raises(HTTPException) as exc_info:
            asyncio.run(server.authenticate())

        assert exc_info.value.status_code == 401
        assert expected_name in exc_info.value.detail, (
            f"Expected '{expected_name}' in error detail, got: {exc_info.value.detail!r}"
        )

    @given(mcp_cls=_mcp_class, creds=_invalid_credentials)
    @_PBT_SETTINGS
    def test_call_unauthed_error_contains_service_name(self, mcp_cls, creds):
        """**Validates: Requirements 6.5**

        For any MCP server that is not authenticated, calling call() must
        raise an HTTPException whose detail contains the service name.
        """
        server = mcp_cls(credentials=creds)
        expected_name = mcp_cls.__name__

        with __import__("pytest").raises(HTTPException) as exc_info:
            asyncio.run(server.call("get_recent_commits", {}))

        assert exc_info.value.status_code == 401
        assert expected_name in exc_info.value.detail, (
            f"Expected '{expected_name}' in error detail, got: {exc_info.value.detail!r}"
        )


# ===================================================================
# Property 13: MCP transient failure retry
# Feature: ai-work-copilot, Property 13: MCP transient failure retry
# ===================================================================


class TestMCPTransientRetryProperty:
    """For any MCP server call that fails with a transient error, the system
    must retry exactly once. If retry succeeds, result is returned. If retry
    also fails, the error is reported."""

    @given(mcp_cls=_mcp_class, error=_transient_error)
    @_PBT_SETTINGS
    def test_transient_error_retries_exactly_once_then_fails(self, mcp_cls, error):
        """**Validates: Requirements 6.6**

        For any MCP server call that fails with a transient error on both
        attempts, call_with_retry must call the underlying call() exactly
        twice (1 original + 1 retry) before raising the error.
        """
        server = mcp_cls(credentials={"token": "test-key"})
        asyncio.run(server.authenticate())

        call_count = 0

        async def _failing_call(method, params):
            nonlocal call_count
            call_count += 1
            raise error.__class__(str(error))

        server.call = _failing_call

        try:
            asyncio.run(server.call_with_retry("some_method", {}))
            assert False, "Expected an exception to be raised"
        except (ConnectionError, TimeoutError, Exception):
            pass

        assert call_count == 2, (
            f"Expected exactly 2 calls (1 + 1 retry), got {call_count}"
        )

    @given(mcp_cls=_mcp_class, error=_transient_error)
    @_PBT_SETTINGS
    def test_transient_error_retry_succeeds_returns_result(self, mcp_cls, error):
        """**Validates: Requirements 6.6**

        For any MCP server call that fails with a transient error on the
        first attempt but succeeds on retry, call_with_retry must return
        the successful result.
        """
        server = mcp_cls(credentials={"token": "test-key"})
        asyncio.run(server.authenticate())

        call_count = 0
        expected_result = {"status": "ok", "data": "test"}

        async def _flaky_call(method, params):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise error.__class__(str(error))
            return expected_result

        server.call = _flaky_call

        result = asyncio.run(server.call_with_retry("some_method", {}))

        assert result == expected_result, (
            f"Expected {expected_result}, got {result}"
        )
        assert call_count == 2, (
            f"Expected exactly 2 calls (1 failed + 1 success), got {call_count}"
        )
