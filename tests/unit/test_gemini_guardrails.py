"""Unit tests for GeminiClient safety settings and ResponseFilter.

Covers safety settings configuration, system prompt constraints,
generate/summarize/extract calls, and response filtering for blocked,
flagged, and safe responses.
"""

from unittest.mock import patch, MagicMock, AsyncMock

import pytest

from backend.gemini_client import GeminiClient, SAFETY_SETTINGS, SYSTEM_PROMPT
from backend.response_filter import ResponseFilter


# ===================================================================
# Helpers — mock Gemini response objects
# ===================================================================

def _make_safe_response(text="Work summary for today."):
    """Create a mock Gemini response that passes safety checks."""
    rating = MagicMock()
    rating.probability = "LOW"

    candidate = MagicMock()
    candidate.finish_reason = "STOP"
    candidate.safety_ratings = [rating]

    response = MagicMock()
    response.candidates = [candidate]
    response.text = text
    return response


def _make_blocked_response_no_candidates():
    """Response with empty candidates list (fully blocked)."""
    response = MagicMock()
    response.candidates = []
    return response


def _make_safety_finish_response():
    """Response where finish_reason is SAFETY."""
    candidate = MagicMock()
    candidate.finish_reason = "SAFETY"
    candidate.safety_ratings = []

    response = MagicMock()
    response.candidates = [candidate]
    return response


def _make_medium_rating_response():
    """Response with a MEDIUM probability safety rating."""
    rating = MagicMock()
    rating.probability = "MEDIUM"

    candidate = MagicMock()
    candidate.finish_reason = "STOP"
    candidate.safety_ratings = [rating]

    response = MagicMock()
    response.candidates = [candidate]
    return response


def _make_high_rating_response():
    """Response with a HIGH probability safety rating."""
    rating = MagicMock()
    rating.probability = "HIGH"

    candidate = MagicMock()
    candidate.finish_reason = "STOP"
    candidate.safety_ratings = [rating]

    response = MagicMock()
    response.candidates = [candidate]
    return response


# ===================================================================
# 1. GeminiClient — Safety Settings Configuration
# ===================================================================

class TestGeminiClientSafetySettings:
    """Safety settings are configured for all 4 harm categories."""

    def test_safety_settings_has_four_categories(self):
        assert len(SAFETY_SETTINGS) == 4

    def test_safety_settings_all_block_medium_and_above(self):
        expected_categories = {
            "HARM_CATEGORY_HARASSMENT",
            "HARM_CATEGORY_HATE_SPEECH",
            "HARM_CATEGORY_SEXUALLY_EXPLICIT",
            "HARM_CATEGORY_DANGEROUS_CONTENT",
        }
        actual_categories = {s.category for s in SAFETY_SETTINGS}
        assert actual_categories == expected_categories

        for setting in SAFETY_SETTINGS:
            assert setting.threshold == "BLOCK_MEDIUM_AND_ABOVE"


# ===================================================================
# 2. GeminiClient — System Prompt
# ===================================================================

class TestGeminiClientSystemPrompt:
    """System prompt constrains responses to work-related topics."""

    def test_system_prompt_contains_work_constraint(self):
        assert "work" in SYSTEM_PROMPT.lower()

    def test_system_prompt_mentions_engineering(self):
        assert "engineering" in SYSTEM_PROMPT.lower()

    def test_system_prompt_mentions_decline_inappropriate(self):
        assert "decline" in SYSTEM_PROMPT.lower() or "refuse" in SYSTEM_PROMPT.lower()

    @patch("backend.gemini_client.genai")
    def test_model_created_with_client(self, mock_genai):
        GeminiClient(api_key="test-key")
        mock_genai.Client.assert_called_once_with(api_key="test-key")


# ===================================================================
# 3. GeminiClient — generate() calls
# ===================================================================

class TestGeminiClientGenerate:
    """generate() calls client.aio.models.generate_content with safety settings."""

    @pytest.mark.asyncio
    @patch("backend.gemini_client.genai")
    async def test_generate_calls_generate_content(self, mock_genai):
        mock_client = MagicMock()
        mock_client.aio.models.generate_content = AsyncMock(return_value=_make_safe_response())
        mock_genai.Client.return_value = mock_client

        client = GeminiClient(api_key="test-key")
        await client.generate("Summarize my commits")

        mock_client.aio.models.generate_content.assert_called_once()

    @pytest.mark.asyncio
    @patch("backend.gemini_client.genai")
    async def test_generate_passes_safety_settings(self, mock_genai):
        mock_client = MagicMock()
        mock_client.aio.models.generate_content = AsyncMock(return_value=_make_safe_response())
        mock_genai.Client.return_value = mock_client

        client = GeminiClient(api_key="test-key")
        await client.generate("What did I work on?")

        call_kwargs = mock_client.aio.models.generate_content.call_args[1]
        config = call_kwargs["config"]
        assert config.safety_settings == SAFETY_SETTINGS

    @pytest.mark.asyncio
    @patch("backend.gemini_client.genai")
    async def test_generate_passes_prompt(self, mock_genai):
        mock_client = MagicMock()
        mock_client.aio.models.generate_content = AsyncMock(return_value=_make_safe_response())
        mock_genai.Client.return_value = mock_client

        client = GeminiClient(api_key="test-key")
        await client.generate("List my PRs")

        call_kwargs = mock_client.aio.models.generate_content.call_args[1]
        assert call_kwargs["contents"] == "List my PRs"


# ===================================================================
# 4. GeminiClient — summarize() and extract()
# ===================================================================

class TestGeminiClientConvenience:
    """summarize() and extract() return text from response."""

    @pytest.mark.asyncio
    @patch("backend.gemini_client.genai")
    async def test_summarize_returns_text(self, mock_genai):
        mock_client = MagicMock()
        mock_client.aio.models.generate_content = AsyncMock(return_value=_make_safe_response("Summary of work."))
        mock_genai.Client.return_value = mock_client

        client = GeminiClient(api_key="test-key")
        result = await client.summarize("Long text about commits and PRs")

        assert result == "Summary of work."

    @pytest.mark.asyncio
    @patch("backend.gemini_client.genai")
    async def test_extract_returns_text(self, mock_genai):
        mock_client = MagicMock()
        mock_client.aio.models.generate_content = AsyncMock(return_value=_make_safe_response("Action items extracted."))
        mock_genai.Client.return_value = mock_client

        client = GeminiClient(api_key="test-key")
        result = await client.extract("Meeting notes...", "Extract action items")

        assert result == "Action items extracted."


# ===================================================================
# 5. ResponseFilter — blocked responses (False, fallback)
# ===================================================================

class TestResponseFilterBlocked:
    """check_response() returns (False, fallback) for unsafe responses."""

    def test_no_candidates_returns_false(self):
        response = _make_blocked_response_no_candidates()
        is_safe, text = ResponseFilter.check_response(response)
        assert is_safe is False
        assert text == ResponseFilter.SAFE_FALLBACK

    def test_safety_finish_reason_returns_false(self):
        response = _make_safety_finish_response()
        is_safe, text = ResponseFilter.check_response(response)
        assert is_safe is False
        assert text == ResponseFilter.SAFE_FALLBACK

    def test_medium_probability_returns_false(self):
        response = _make_medium_rating_response()
        is_safe, text = ResponseFilter.check_response(response)
        assert is_safe is False
        assert text == ResponseFilter.SAFE_FALLBACK

    def test_high_probability_returns_false(self):
        response = _make_high_rating_response()
        is_safe, text = ResponseFilter.check_response(response)
        assert is_safe is False
        assert text == ResponseFilter.SAFE_FALLBACK


# ===================================================================
# 6. ResponseFilter — safe responses (True, text)
# ===================================================================

class TestResponseFilterSafe:
    """check_response() returns (True, text) for safe responses."""

    def test_safe_response_returns_true_and_text(self):
        response = _make_safe_response("Here is your standup report.")
        is_safe, text = ResponseFilter.check_response(response)
        assert is_safe is True
        assert text == "Here is your standup report."

    def test_safe_response_with_low_rating(self):
        response = _make_safe_response("All clear.")
        is_safe, text = ResponseFilter.check_response(response)
        assert is_safe is True
        assert text == "All clear."


# ===================================================================
# 7. ResponseFilter — SAFE_FALLBACK message
# ===================================================================

class TestResponseFilterFallback:
    """SAFE_FALLBACK message is correct."""

    def test_fallback_message_content(self):
        expected = (
            "I can only help with work-related questions. "
            "Please ask about your activity, meetings, standups, or work context."
        )
        assert ResponseFilter.SAFE_FALLBACK == expected
