"""Slack MCP server — provides messaging and channel operations via Slack Web API."""

from __future__ import annotations

from datetime import datetime, timezone

import httpx
from fastapi import HTTPException

from backend.mcp.base import APIError, MCPServer, raise_for_api_status
from backend.models.mcp import Message

_SLACK_BASE = "https://slack.com/api"


class SlackMCP(MCPServer):
    """MCP server for Slack operations via the Slack Web API."""

    def _client(self) -> httpx.AsyncClient:
        if self._http_client is not None:
            return self._http_client
        token = (self.credentials or {}).get("api_key", "")
        return httpx.AsyncClient(
            base_url=_SLACK_BASE,
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            timeout=30.0,
        )

    def _check_slack_ok(self, data: dict) -> None:
        """Raise APIError if Slack response has ok=false."""
        if not data.get("ok", False):
            error_code = data.get("error", "unknown_error")
            raise APIError(self.service_name, 200, f"Slack API error: {error_code}")

    async def call(self, method: str, params: dict) -> dict:
        if not self.authenticated:
            raise HTTPException(status_code=401, detail=f"Not authenticated with {self.service_name}")
        dispatch = {
            "post_message": self._call_post_message,
            "send_dm": self._call_send_dm,
            "get_channel_messages": self._call_get_channel_messages,
        }
        handler = dispatch.get(method)
        if handler is None:
            raise ValueError(f"Unknown method: {method}")
        return await handler(params)

    async def post_message(self, channel: str, text: str) -> bool:
        if not self.authenticated:
            raise HTTPException(status_code=401, detail=f"Not authenticated with {self.service_name}")
        client = self._client()
        try:
            resp = await client.post("chat.postMessage", json={"channel": channel, "text": text})
            raise_for_api_status(self.service_name, resp)
            data = resp.json()
            self._check_slack_ok(data)
            return True
        finally:
            if self._http_client is None:
                await client.aclose()

    async def send_dm(self, user: str, text: str) -> bool:
        if not self.authenticated:
            raise HTTPException(status_code=401, detail=f"Not authenticated with {self.service_name}")
        client = self._client()
        try:
            # Open DM conversation
            open_resp = await client.post("conversations.open", json={"users": user})
            raise_for_api_status(self.service_name, open_resp)
            open_data = open_resp.json()
            self._check_slack_ok(open_data)
            channel_id = open_data.get("channel", {}).get("id", "")
            # Send message
            msg_resp = await client.post("chat.postMessage", json={"channel": channel_id, "text": text})
            raise_for_api_status(self.service_name, msg_resp)
            msg_data = msg_resp.json()
            self._check_slack_ok(msg_data)
            return True
        finally:
            if self._http_client is None:
                await client.aclose()

    async def get_channel_messages(self, channel: str, limit: int = 10) -> list[Message]:
        if not self.authenticated:
            raise HTTPException(status_code=401, detail=f"Not authenticated with {self.service_name}")
        client = self._client()
        try:
            resp = await client.get("conversations.history", params={"channel": channel, "limit": limit})
            raise_for_api_status(self.service_name, resp)
            data = resp.json()
            self._check_slack_ok(data)
            messages = []
            for msg in data.get("messages", []):
                ts_float = float(msg.get("ts", "0"))
                messages.append(Message(
                    id=msg.get("ts", ""),
                    channel=channel,
                    author=msg.get("user", "unknown"),
                    text=msg.get("text", ""),
                    timestamp=datetime.fromtimestamp(ts_float, tz=timezone.utc),
                ))
            return messages[:limit]
        finally:
            if self._http_client is None:
                await client.aclose()

    # -- internal dispatch wrappers ----------------------------------------

    async def _call_post_message(self, params: dict) -> dict:
        result = await self.post_message(params["channel"], params["text"])
        return {"ok": result}

    async def _call_send_dm(self, params: dict) -> dict:
        result = await self.send_dm(params["user"], params["text"])
        return {"ok": result}

    async def _call_get_channel_messages(self, params: dict) -> dict:
        messages = await self.get_channel_messages(params["channel"], params.get("limit", 10))
        return {"messages": [m.model_dump() for m in messages]}
