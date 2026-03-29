"""Gemini API client wrapper with safety settings and work-scoped system prompt."""

import os

from google import genai
from google.genai import types


SAFETY_SETTINGS = [
    types.SafetySetting(
        category="HARM_CATEGORY_HARASSMENT",
        threshold="BLOCK_MEDIUM_AND_ABOVE",
    ),
    types.SafetySetting(
        category="HARM_CATEGORY_HATE_SPEECH",
        threshold="BLOCK_MEDIUM_AND_ABOVE",
    ),
    types.SafetySetting(
        category="HARM_CATEGORY_SEXUALLY_EXPLICIT",
        threshold="BLOCK_MEDIUM_AND_ABOVE",
    ),
    types.SafetySetting(
        category="HARM_CATEGORY_DANGEROUS_CONTENT",
        threshold="BLOCK_MEDIUM_AND_ABOVE",
    ),
]

SYSTEM_PROMPT = (
    "You are AI Work Copilot, a professional engineering assistant. "
    "You ONLY answer questions related to: engineering activity, code, pull requests, "
    "commits, Jira tickets, meetings, standups, team workflows, and work context. "
    "If a user asks something abusive, offensive, inappropriate, or completely unrelated "
    "to work, politely decline and redirect them to work-related topics. "
    "Never generate harmful, offensive, or inappropriate content."
)

MODEL_NAME = "gemini-2.0-flash"


class GeminiClient:
    """Wrapper around google.genai for agent use."""

    def __init__(self, api_key: str | None = None):
        key = api_key or os.environ.get("GEMINI_API_KEY", "")
        self._client = genai.Client(api_key=key) if key else None

    async def generate(self, prompt: str | list):
        """Generate content with safety settings and system prompt enforced."""
        if self._client is None:
            raise RuntimeError("Gemini API key not configured")
        return await self._client.aio.models.generate_content(
            model=MODEL_NAME,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                safety_settings=SAFETY_SETTINGS,
            ),
        )

    async def chat(self, messages: list):
        """Multi-turn conversation. *messages* is a list of dicts with 'role' and 'parts'."""
        if self._client is None:
            raise RuntimeError("Gemini API key not configured")
        contents = []
        for msg in messages:
            contents.append(
                types.Content(
                    role=msg.get("role", "user"),
                    parts=[types.Part(text=p) if isinstance(p, str) else p for p in msg.get("parts", [])],
                )
            )
        return await self._client.aio.models.generate_content(
            model=MODEL_NAME,
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                safety_settings=SAFETY_SETTINGS,
            ),
        )

    async def summarize(self, text: str) -> str:
        """Convenience: summarise *text* and return the summary string."""
        prompt = f"Summarize the following work-related content concisely:\n\n{text}"
        response = await self.generate(prompt)
        return response.text

    async def extract(self, text: str, instruction: str) -> str:
        """Convenience: extract information from *text* per *instruction*."""
        prompt = f"{instruction}\n\n{text}"
        response = await self.generate(prompt)
        return response.text
