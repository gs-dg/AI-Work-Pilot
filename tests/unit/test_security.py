"""Unit tests for security layer: AuditLogger, rate limiting, CORS, and size limits."""

import asyncio
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.models.enums import AuditEventType
from backend.security.audit import AuditLogger
from backend.security.cors import CORS_ORIGIN, setup_cors
from backend.security.rate_limit import RATE_LIMIT_DEFAULT, limiter, setup_rate_limiting
from backend.security.size_limit import (
    DEFAULT_MAX_BODY_SIZE,
    UPLOAD_MAX_BODY_SIZE,
    setup_size_limiting,
)


# ---------------------------------------------------------------------------
# 1. AuditLogger
# ---------------------------------------------------------------------------
class TestAuditLogger:
    """Tests for AuditLogger.log() and get_entries()."""

    @pytest.fixture()
    def logger(self):
        return AuditLogger()

    def test_log_creates_entry_with_correct_event_type(self, logger):
        asyncio.run(
            logger.log("auth_success", "DgUser", {"action": "login"})
        )
        entries = logger.get_entries()
        assert len(entries) == 1
        assert entries[0].event_type == AuditEventType.AUTH_SUCCESS

    def test_log_creates_entry_with_correct_user_id(self, logger):
        asyncio.run(
            logger.log("auth_failure", "bad-actor", {"reason": "wrong password"})
        )
        entries = logger.get_entries()
        assert entries[0].user_id == "bad-actor"

    def test_log_creates_entry_with_utc_timestamp(self, logger):
        before = datetime.now(timezone.utc)
        asyncio.run(
            logger.log("settings_change", "DgUser", {"field": "theme"})
        )
        after = datetime.now(timezone.utc)
        ts = logger.get_entries()[0].timestamp
        assert before <= ts <= after

    def test_log_stores_details(self, logger):
        details = {"service": "jira", "key": "updated"}
        asyncio.run(
            logger.log("credential_update", "DgUser", details)
        )
        assert logger.get_entries()[0].details == details

    def test_log_stores_ip_address(self, logger):
        asyncio.run(
            logger.log(
                "auth_attempt", "DgUser", {}, ip_address="192.168.1.1"
            )
        )
        assert logger.get_entries()[0].ip_address == "192.168.1.1"

    def test_log_ip_address_defaults_to_none(self, logger):
        asyncio.run(
            logger.log("auth_attempt", "DgUser", {})
        )
        assert logger.get_entries()[0].ip_address is None

    def test_get_entries_returns_all_logged_events(self, logger):
        asyncio.run(logger.log("auth_success", "user1", {}))
        asyncio.run(logger.log("auth_failure", "user2", {}))
        asyncio.run(logger.log("settings_change", "user1", {}))
        assert len(logger.get_entries()) == 3

    def test_get_entries_returns_copy(self, logger):
        """Mutating the returned list should not affect internal state."""
        asyncio.run(logger.log("auth_success", "DgUser", {}))
        entries = logger.get_entries()
        entries.clear()
        assert len(logger.get_entries()) == 1

    def test_get_entries_empty_initially(self, logger):
        assert logger.get_entries() == []

    def test_log_invalid_event_type_raises(self, logger):
        with pytest.raises(ValueError):
            asyncio.run(logger.log("not_a_real_event", "DgUser", {}))

    def test_entries_ordered_chronologically(self, logger):
        for evt in ["auth_attempt", "auth_success", "settings_change"]:
            asyncio.run(logger.log(evt, "DgUser", {}))
        entries = logger.get_entries()
        timestamps = [e.timestamp for e in entries]
        assert timestamps == sorted(timestamps)


# ---------------------------------------------------------------------------
# 2. Rate limiting setup
# ---------------------------------------------------------------------------
class TestRateLimiting:
    """Tests for rate limiter instance and setup."""

    def test_limiter_instance_exists(self):
        assert limiter is not None

    def test_default_rate_limit_value(self):
        assert RATE_LIMIT_DEFAULT == "60/minute"

    def test_setup_rate_limiting_attaches_limiter_to_app(self):
        app = FastAPI()
        setup_rate_limiting(app)
        assert app.state.limiter is limiter

    def test_setup_rate_limiting_adds_exception_handler(self):
        app = FastAPI()
        handlers_before = len(app.exception_handlers)
        setup_rate_limiting(app)
        assert len(app.exception_handlers) > handlers_before


# ---------------------------------------------------------------------------
# 3. CORS setup
# ---------------------------------------------------------------------------
class TestCORS:
    """Tests for CORS middleware configuration."""

    def test_default_cors_origin(self):
        assert CORS_ORIGIN == "http://localhost:5173"

    def test_setup_cors_adds_middleware(self):
        app = FastAPI()
        middleware_count_before = len(app.user_middleware)
        setup_cors(app)
        assert len(app.user_middleware) > middleware_count_before

    def test_cors_preflight_returns_allow_origin(self):
        app = FastAPI()
        setup_cors(app)

        @app.get("/test")
        async def test_endpoint():
            return {"ok": True}

        client = TestClient(app)
        resp = client.options(
            "/test",
            headers={
                "Origin": CORS_ORIGIN,
                "Access-Control-Request-Method": "GET",
            },
        )
        assert resp.headers.get("access-control-allow-origin") == CORS_ORIGIN

    def test_cors_disallows_unknown_origin(self):
        app = FastAPI()
        setup_cors(app)

        @app.get("/test")
        async def test_endpoint():
            return {"ok": True}

        client = TestClient(app)
        resp = client.get("/test", headers={"Origin": "https://evil.com"})
        # The allow-origin header should NOT be set for disallowed origins
        assert resp.headers.get("access-control-allow-origin") != "https://evil.com"


# ---------------------------------------------------------------------------
# 4. Size limit constants
# ---------------------------------------------------------------------------
class TestSizeLimitConstants:
    """Tests for size limit constant values."""

    def test_default_max_body_size_is_1mb(self):
        assert DEFAULT_MAX_BODY_SIZE == 1 * 1024 * 1024

    def test_upload_max_body_size_is_50mb(self):
        assert UPLOAD_MAX_BODY_SIZE == 50 * 1024 * 1024

    def test_setup_size_limiting_adds_middleware(self):
        app = FastAPI()
        middleware_count_before = len(app.user_middleware)
        setup_size_limiting(app)
        assert len(app.user_middleware) > middleware_count_before
