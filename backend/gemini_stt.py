"""Gemini-based speech-to-text transcription."""

import os

from google import genai

from backend.models.meeting import TranscriptionResult


class GeminiSTT:
    """Speech-to-text using Gemini API file upload."""

    SUPPORTED_EXTENSIONS = {"wav", "mp3", "m4a"}

    def __init__(self, api_key: str | None = None):
        key = api_key or os.environ.get("GEMINI_API_KEY", "")
        self._client = genai.Client(api_key=key) if key else None

    async def transcribe(self, audio_path: str) -> TranscriptionResult:
        """Upload *audio_path* to Gemini and return a transcription."""
        if self._client is None:
            raise RuntimeError("Gemini API key not configured")
        audio_file = self._client.files.upload(file=audio_path)
        response = self._client.models.generate_content(
            model="gemini-2.0-flash",
            contents=["Transcribe this audio recording accurately.", audio_file],
        )
        return TranscriptionResult(
            text=response.text,
            language="auto-detected",
            duration_seconds=0.0,
        )

    @staticmethod
    def validate_format(filename: str) -> bool:
        """Return True if *filename* has a WAV, MP3, or M4A extension (case-insensitive)."""
        ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
        return ext in GeminiSTT.SUPPORTED_EXTENSIONS
