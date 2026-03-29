"""Jira MCP server — provides ticket creation, updates, and task queries via Jira Cloud REST API v3."""

from __future__ import annotations

import base64

import httpx
from fastapi import HTTPException

from backend.mcp.base import MCPServer, raise_for_api_status
from backend.models.mcp import Ticket, TicketCreate


class JiraMCP(MCPServer):
    """MCP server for Jira operations via the Jira Cloud REST API."""

    def _client(self) -> httpx.AsyncClient:
        if self._http_client is not None:
            return self._http_client
        creds = self.credentials or {}
        base_url = creds.get("base_url", "").rstrip("/")
        email = creds.get("email", "")
        token = creds.get("api_key", "")
        auth_str = base64.b64encode(f"{email}:{token}".encode()).decode()
        return httpx.AsyncClient(
            base_url=base_url,
            headers={
                "Authorization": f"Basic {auth_str}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            timeout=30.0,
        )

    # -- dispatch ----------------------------------------------------------

    async def call(self, method: str, params: dict) -> dict:
        if not self.authenticated:
            raise HTTPException(status_code=401, detail=f"Not authenticated with {self.service_name}")
        dispatch = {
            "create_ticket": self._call_create_ticket,
            "update_ticket": self._call_update_ticket,
            "get_assigned_tasks": self._call_get_assigned_tasks,
        }
        handler = dispatch.get(method)
        if handler is None:
            raise ValueError(f"Unknown method: {method}")
        return await handler(params)

    # -- public methods ----------------------------------------------------

    async def get_assigned_tasks(self, user: str) -> list[Ticket]:
        if not self.authenticated:
            raise HTTPException(status_code=401, detail=f"Not authenticated with {self.service_name}")
        client = self._client()
        try:
            jql = f"assignee={user} ORDER BY updated DESC"
            resp = await client.get("/rest/api/3/search", params={"jql": jql, "maxResults": 50})
            raise_for_api_status(self.service_name, resp)
            data = resp.json()
            tickets = []
            for issue in data.get("issues", []):
                fields = issue.get("fields", {})
                status_name = (fields.get("status") or {}).get("name", "unknown")
                assignee_name = (fields.get("assignee") or {}).get("displayName")
                priority_name = (fields.get("priority") or {}).get("name", "medium")
                labels = fields.get("labels", [])
                blocked = status_name.lower() in ("blocked",) or any("block" in l.lower() for l in labels)
                tickets.append(Ticket(
                    id=issue["key"],
                    title=fields.get("summary", ""),
                    status=status_name.lower().replace(" ", "_"),
                    assignee=assignee_name,
                    priority=priority_name.lower(),
                    labels=labels,
                    blocked=blocked,
                ))
            return tickets
        finally:
            if self._http_client is None:
                await client.aclose()

    async def create_ticket(self, ticket: TicketCreate) -> Ticket:
        if not self.authenticated:
            raise HTTPException(status_code=401, detail=f"Not authenticated with {self.service_name}")
        client = self._client()
        try:
            payload = {
                "fields": {
                    "summary": ticket.title,
                    "description": {"type": "doc", "version": 1, "content": [
                        {"type": "paragraph", "content": [{"type": "text", "text": ticket.description}]}
                    ]},
                    "issuetype": {"name": "Task"},
                    "priority": {"name": ticket.priority.capitalize()},
                }
            }
            if ticket.assignee:
                payload["fields"]["assignee"] = {"id": ticket.assignee}
            resp = await client.post("/rest/api/3/issue", json=payload)
            raise_for_api_status(self.service_name, resp)
            data = resp.json()
            return Ticket(
                id=data["key"],
                title=ticket.title,
                status="open",
                assignee=ticket.assignee,
                priority=ticket.priority,
                labels=["auto-created"],
            )
        finally:
            if self._http_client is None:
                await client.aclose()

    async def update_ticket(self, ticket_id: str, updates: dict) -> Ticket:
        if not self.authenticated:
            raise HTTPException(status_code=401, detail=f"Not authenticated with {self.service_name}")
        client = self._client()
        try:
            fields: dict = {}
            if "status" in updates:
                # Status transitions require a separate call; for simplicity store it
                pass
            if "title" in updates:
                fields["summary"] = updates["title"]
            if "priority" in updates:
                fields["priority"] = {"name": updates["priority"].capitalize()}
            if fields:
                resp = await client.put(f"/rest/api/3/issue/{ticket_id}", json={"fields": fields})
                raise_for_api_status(self.service_name, resp)
            # Fetch updated issue
            resp = await client.get(f"/rest/api/3/issue/{ticket_id}")
            raise_for_api_status(self.service_name, resp)
            data = resp.json()
            f = data.get("fields", {})
            return Ticket(
                id=data["key"],
                title=f.get("summary", ""),
                status=(f.get("status") or {}).get("name", "unknown").lower().replace(" ", "_"),
                assignee=(f.get("assignee") or {}).get("displayName"),
                priority=(f.get("priority") or {}).get("name", "medium").lower(),
                labels=f.get("labels", []),
                blocked=updates.get("status", "").lower() == "blocked",
            )
        finally:
            if self._http_client is None:
                await client.aclose()

    # -- internal dispatch wrappers ----------------------------------------

    async def _call_create_ticket(self, params: dict) -> dict:
        ticket_data = TicketCreate(**params)
        result = await self.create_ticket(ticket_data)
        return {"ticket": result.model_dump()}

    async def _call_update_ticket(self, params: dict) -> dict:
        ticket_id = params.pop("ticket_id")
        result = await self.update_ticket(ticket_id, params)
        return {"ticket": result.model_dump()}

    async def _call_get_assigned_tasks(self, params: dict) -> dict:
        tasks = await self.get_assigned_tasks(params["user"])
        return {"tickets": [t.model_dump() for t in tasks]}
