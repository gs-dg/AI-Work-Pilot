"""Unit tests for GeminiSTT speech-to-text transcription.

Covers format validation (accepted/rejected extensions, case-insensitivity,
no-extension files) and transcription success/error handling with mocked genai.
"""

from unittest.mock import patch, MagicMock

import pytest

from backend.gemini_stt import GeminiSTT
from backend.models.meeting import TranscriptionResult


# ===================================================================
# 1. validate_format — accepted extensions
# ===================================================================

class TestValidateFormatAccepted:
    """validate_format() should accept WAV, MP3, M4A (case-insensitive)."""

    @pytest.mark.parametrize("filename", [
        "recording.wav", "recording.mp3", "recording.m4a",
    ])
    def test_accepts_supported_lowercase(self, filename):
        assert GeminiSTT.validate_format(filename) is True

    @pytest.mark.parametrize("filename", [
        "recording.WAV", "recording.MP3", "recording.M4A",
    ])
    def test_accepts_supported_uppercase(self, filename):
        assert GeminiSTT.validate_format(filename) is True

    @pytest.mark.parametrize("filename", [
        "recording.Wav", "recording.Mp3", "recording.M4a",
    ])
    def test_accepts_supported_mixed_case(self, filename):
        assert GeminiSTT.validate_format(filename) is True

    def test_accepts_path_with_directories(self):
        assert GeminiSTT.validate_format("/tmp/uploads/meeting.wav") is True


# ===================================================================
# 2. validate_format — rejected extensions
# ===================================================================

class TestValidateFormatRejected:
    """validate_format() should reject unsupported extensions."""

    @pytest.mark.parametrize("filename", [
        "document.txt", "report.pdf", "malware.exe",
        "image.png", "video.mp4", "archive.zip",
    ])
    def test_rejects_unsupported_extensions(self, filename):
        assert GeminiSTT.validate_format(filename) is False

    def test_rejects_file_with_no_extension(self):
        assert GeminiSTT.validate_format("README") is False

    def test_rejects_empty_string(self):
        assert GeminiSTT.validate_format("") is False

    def test_rejects_dot_only(self):
        assert GeminiSTT.validate_format(".") is False


# ===================================================================
# 3. transcribe — success path (mocked genai)
# ===================================================================

class TestTranscribeSuccess:
    """transcribe() returns TranscriptionResult on success."""

    @pytest.mark.asyncio
    @patch("backend.gemini_stt.genai")
    async def test_transcribe_returns_transcription_result(self, mock_genai):
        mock_response = MagicMock()
        mock_response.text = "Hello, this is the meeting transcript."

        mock_client = MagicMock()
        mock_client.files.upload.return_value = MagicMock()
        mock_client.models.generate_content.return_value = mock_response
        mock_genai.Client.return_value = mock_client

        stt = GeminiSTT(api_key="test-key")
        result = await stt.transcribe("/tmp/meeting.wav")

        assert isinstance(result, TranscriptionResult)
        assert result.text == "Hello, this is the meeting transcript."
        assert result.language == "auto-detected"
        assert result.duration_seconds == 0.0

    @pytest.mark.asyncio
    @patch("backend.gemini_stt.genai")
    async def test_transcribe_calls_upload_file(self, mock_genai):
        mock_response = MagicMock()
        mock_response.text = "Transcript text"

        mock_client = MagicMock()
        mock_client.files.upload.return_value = MagicMock(name="uploaded_file")
        mock_client.models.generate_content.return_value = mock_response
        mock_genai.Client.return_value = mock_client

        stt = GeminiSTT(api_key="test-key")
        await stt.transcribe("/tmp/audio.mp3")

        mock_client.files.upload.assert_called_once_with(file="/tmp/audio.mp3")

    @pytest.mark.asyncio
    @patch("backend.gemini_stt.genai")
    async def test_transcribe_calls_generate_content(self, mock_genai):
        mock_response = MagicMock()
        mock_response.text = "Transcript"

        uploaded = MagicMock()
        mock_client = MagicMock()
        mock_client.files.upload.return_value = uploaded
        mock_client.models.generate_content.return_value = mock_response
        mock_genai.Client.return_value = mock_client

        stt = GeminiSTT(api_key="test-key")
        await stt.transcribe("/tmp/audio.wav")

        mock_client.models.generate_content.assert_called_once()
        call_kwargs = mock_client.models.generate_content.call_args[1]
        assert call_kwargs["contents"][0] == "Transcribe this audio recording accurately."
        assert call_kwargs["contents"][1] is uploaded


# ===================================================================
# 4. transcribe — error handling (mocked genai)
# ===================================================================

class TestTranscribeErrors:
    """transcribe() propagates errors when Gemini API fails."""

    @pytest.mark.asyncio
    @patch("backend.gemini_stt.genai")
    async def test_transcribe_raises_on_upload_failure(self, mock_genai):
        mock_client = MagicMock()
        mock_client.files.upload.side_effect = Exception("Upload failed")
        mock_genai.Client.return_value = mock_client

        stt = GeminiSTT(api_key="test-key")
        with pytest.raises(Exception, match="Upload failed"):
            await stt.transcribe("/tmp/bad_audio.wav")

    @pytest.mark.asyncio
    @patch("backend.gemini_stt.genai")
    async def test_transcribe_raises_on_generate_failure(self, mock_genai):
        mock_client = MagicMock()
        mock_client.files.upload.return_value = MagicMock()
        mock_client.models.generate_content.side_effect = Exception("API error")
        mock_genai.Client.return_value = mock_client

        stt = GeminiSTT(api_key="test-key")
        with pytest.raises(Exception, match="API error"):
            await stt.transcribe("/tmp/audio.wav")
