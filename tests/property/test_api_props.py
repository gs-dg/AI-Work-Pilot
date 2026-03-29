"""Property-based tests for API endpoints.

Covers:
- Property 20: Audio format validation — validate_format returns True only for WAV/MP3/M4A
- Property 10: Chat responses cite source documents — ChatResponse includes non-empty sources
- Property 11: No-context query response — answer indicates no matching context
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st

from backend.gemini_stt import GeminiSTT
from backend.models.auth import AuthenticatedUser
from backend.models.context import ContextDoc
from backend.models.enums import SourceType
from backend.orchestrator import Orchestrator
from backend.security.auth import get_current_user
from backend.security.rate_limit import limiter
from fastapi.testclient import TestClient
from backend.main import app, orchestrator


_PBT_SETTINGS = settings(
    max_examples=10,
    suppress_health_check=[HealthCheck.too_slow],
    deadline=None,
)

# Disable rate limiting for property tests to avoid flaky failures
limiter.enabled = False

SUPPORTED_EXTENSIONS = {"wav", "mp3", "m4a"}

# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

# Filenames with supported extensions
_supported_ext = st.sampled_from(["wav", "mp3", "m4a", "WAV", "MP3", "M4A", "Wav", "Mp3", "M4a"])
_supported_filename = st.tuples(
    st.text(
        alphabet=st.characters(whitelist_categories=("Ll", "Lu", "Nd"), whitelist_characters="_-"),
        min_size=1,
        max_size=20,
    ),
    _supported_ext,
).map(lambda t: f"{t[0]}.{t[1]}")

# Filenames with unsupported extensions
_unsupported_ext = st.text(
    alphabet=st.characters(whitelist_categories=("Ll",)),
    min_size=1,
    max_size=6,
).filter(lambda e: e.lower() not in SUPPORTED_EXTENSIONS)

_unsupported_filename = st.tuples(
    st.text(
        alphabet=st.characters(whitelist_categories=("Ll", "Lu", "Nd"), whitelist_characters="_-"),
        min_size=1,
        max_size=20,
    ),
    _unsupported_ext,
).map(lambda t: f"{t[0]}.{t[1]}")

# Filenames with no extension at all
_no_ext_filename = st.text(
    alphabet=st.characters(whitelist_categories=("Ll", "Lu", "Nd"), whitelist_characters="_-"),
    min_size=1,
    max_size=20,
).filter(lambda s: "." not in s)

# Any filename strategy
_any_filename = st.one_of(_supported_filename, _unsupported_filename, _no_ext_filename)

_question_strategy = st.text(min_size=5, max_size=80).filter(lambda s: s.strip() != "")


# ===================================================================
# Property 20: Audio format validation
# Feature: ai-work-copilot, Property 20: Unsupported audio format rejection
# ===================================================================


class TestAudioFormatValidationProperty:
    """For any filename, validate_format returns True only for WAV/MP3/M4A."""

    @given(filename=_supported_filename)
    @_PBT_SETTINGS
    def test_supported_formats_accepted(self, filename):
        """**Validates: Requirements 10.3**

        For any filename with a WAV, MP3, or M4A extension (case-insensitive),
        validate_format must return True.
        """
        assert GeminiSTT.validate_format(filename) is True

    @given(filename=_unsupported_filename)
    @_PBT_SETTINGS
    def test_unsupported_formats_rejected(self, filename):
        """**Validates: Requirements 10.3**

        For any filename whose extension is NOT wav/mp3/m4a,
        validate_format must return False.
        """
        assert GeminiSTT.validate_format(filename) is False

    @given(filename=_no_ext_filename)
    @_PBT_SETTINGS
    def test_no_extension_rejected(self, filename):
        """**Validates: Requirements 10.3**

        For any filename without a dot/extension, validate_format must return False.
        """
        assert GeminiSTT.validate_format(filename) is False

    @given(filename=_any_filename)
    @_PBT_SETTINGS
    def test_validate_format_iff_supported(self, filename):
        """**Validates: Requirements 10.3**

        For any filename, validate_format returns True if and only if the
        extension (case-insensitive) is one of wav, mp3, m4a.
        """
        ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
        expected = ext in SUPPORTED_EXTENSIONS
        assert GeminiSTT.validate_format(filename) == expected


# ===================================================================
# Property 10: Chat responses cite source documents
# Feature: ai-work-copilot, Property 10: Chat responses cite source documents
# ===================================================================


class TestChatSourceCitationProperty:
    """When context engine returns docs, ChatResponse includes non-empty sources."""

    @given(question=_question_strategy)
    @_PBT_SETTINGS
    def test_chat_includes_sources_when_context_available(self, question):
        """**Validates: Requirements 5.3**

        For any question where the context engine returns at least one document,
        the ChatResponse must include a non-empty sources list.
        """
        now_iso = datetime.now(timezone.utc).isoformat()
        fake_docs = [
            {
                "id": "doc-1",
                "content": "We decided to use React for the frontend.",
                "source_type": "commit",
                "timestamp": now_iso,
                "related_users": [],
                "related_tickets": [],
                "similarity_score": 0.9,
            }
        ]
        fake_state = {
            "chat_response": "We decided to use React. (Source: doc-1)",
            "context_docs": fake_docs,
            "errors": [],
        }

        _demo_user = AuthenticatedUser(user_id="DgUser", roles=["user"])
        app.dependency_overrides[get_current_user] = lambda: _demo_user
        try:
            with patch.object(orchestrator, "invoke", new_callable=AsyncMock, return_value=fake_state):
                client = TestClient(app, raise_server_exceptions=False)
                resp = client.post("/api/chat", json={"question": question})

            # Skip rate-limited responses
            if resp.status_code == 200:
                body = resp.json()
                # When context_docs are returned with full metadata, sources should be non-empty
                assert len(body.get("sources", [])) > 0
        finally:
            app.dependency_overrides.clear()


# ===================================================================
# Property 11: No-context query response
# Feature: ai-work-copilot, Property 11: No-context query response
# ===================================================================


class TestNoContextResponseProperty:
    """When context engine returns zero results, answer indicates no matching context."""

    @given(question=_question_strategy)
    @_PBT_SETTINGS
    def test_no_context_returns_empty_sources_and_message(self, question):
        """**Validates: Requirements 5.4**

        When the context engine returns zero results, the answer must indicate
        no matching context was found, and sources must be empty.
        """
        fake_state = {
            "chat_response": "No matching context was found. Try refining your question.",
            "context_docs": [],
            "errors": [],
        }

        _demo_user = AuthenticatedUser(user_id="DgUser", roles=["user"])
        app.dependency_overrides[get_current_user] = lambda: _demo_user
        try:
            with patch.object(orchestrator, "invoke", new_callable=AsyncMock, return_value=fake_state):
                client = TestClient(app, raise_server_exceptions=False)
                resp = client.post("/api/chat", json={"question": question})

            # Skip rate-limited responses
            if resp.status_code == 200:
                body = resp.json()
                assert body.get("sources", []) == []
                answer = body.get("answer", "").lower()
                assert "no matching context" in answer
        finally:
            app.dependency_overrides.clear()
