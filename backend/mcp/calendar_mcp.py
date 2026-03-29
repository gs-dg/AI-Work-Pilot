"""Calendar MCP server — provides meeting schedules and transcripts via Google Calendar API v3."""

from __future__ import annotations

from datetime import datetime, timezone

import httpx
from fastapi import HTTPException

from backend.mcp.base import MCPServer, raise_for_api_status
from backend.models.mcp import Meeting

_CALENDAR_BASE = "https://www.googleapis.com/calendar/v3"


class CalendarMCP(MCPServer):
    """MCP server for Calendar operations via the Google Calendar API."""

    def _client(self) -> httpx.AsyncClient:
        if self._http_client is not None:
            return self._http_client
        token = (self.credentials or {}).get("api_key", "")
        return httpx.AsyncClient(
            base_url=_CALENDAR_BASE,
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            timeout=30.0,
        )

    async def call(self, method: str, params: dict) -> dict:
        if not self.authenticated:
            raise HTTPException(status_code=401, detail=f"Not authenticated with {self.service_name}")
        dispatch = {
            "get_meetings": self._call_get_meetings,
            "get_meeting_transcripts": self._call_get_meeting_transcripts,
        }
        handler = dispatch.get(method)
        if handler is None:
            raise ValueError(f"Unknown method: {method}")
        return await handler(params)

    async def get_meetings(self, date_range: tuple) -> list[Meeting]:
        if not self.authenticated:
            raise HTTPException(status_code=401, detail=f"Not authenticated with {self.service_name}")
        client = self._client()
        try:
            params: dict = {"singleEvents": "true", "orderBy": "startTime"}
            if len(date_range) >= 1 and date_range[0]:
                params["timeMin"] = date_range[0] if "T" in str(date_range[0]) else f"{date_range[0]}T00:00:00Z"
            if len(date_range) >= 2 and date_range[1]:
                params["timeMax"] = date_range[1] if "T" in str(date_range[1]) else f"{date_range[1]}T23:59:59Z"
            resp = await client.get("/calendars/primary/events", params=params)
            raise_for_api_status(self.service_name, resp)
            data = resp.json()
            meetings = []
            for item in data.get("items", []):
                start_raw = item.get("start", {}).get("dateTime", item.get("start", {}).get("date", ""))
                end_raw = item.get("end", {}).get("dateTime", item.get("end", {}).get("date", ""))
                participants = [a.get("email", "") for a in item.get("attendees", [])]
                meetings.append(Meeting(
                    id=item.get("id", ""),
                    title=item.get("summary", "Untitled"),
                    start_time=datetime.fromisoformat(start_raw.replace("Z", "+00:00")),
                    end_time=datetime.fromisoformat(end_raw.replace("Z", "+00:00")),
                    participants=participants,
                ))
            return meetings
        finally:
            if self._http_client is None:
                await client.aclose()

    async def get_meeting_transcripts(self, meeting_id: str) -> str:
        if not self.authenticated:
            raise HTTPException(status_code=401, detail=f"Not authenticated with {self.service_name}")
        client = self._client()
        try:
            resp = await client.get(f"/calendars/primary/events/{meeting_id}")
            raise_for_api_status(self.service_name, resp)
            data = resp.json()
            description = data.get("description", "")
            if description and description.strip():
                return description
            return f"[No transcript available for meeting {meeting_id}]"
        finally:
            if self._http_client is None:
                await client.aclose()

    # -- internal dispatch wrappers ----------------------------------------

    async def _call_get_meetings(self, params: dict) -> dict:
        date_range = tuple(params.get("date_range", ()))
        meetings = await self.get_meetings(date_range)
        return {"meetings": [m.model_dump() for m in meetings]}

    async def _call_get_meeting_transcripts(self, params: dict) -> dict:
        transcript = await self.get_meeting_transcripts(params["meeting_id"])
        return {"transcript": transcript}
