"""Git MCP server — provides access to commits, pull requests, and diffs via GitHub REST API v3."""

from __future__ import annotations

import os
import re
from datetime import datetime, timezone

import httpx
from fastapi import HTTPException

from backend.mcp.base import MCPServer, raise_for_api_status
from backend.models.mcp import Commit, PR

_DEFAULT_BASE = "https://api.github.com"


class GitMCP(MCPServer):
    """MCP server for Git operations via the GitHub REST API."""

    # -- helpers -----------------------------------------------------------

    def _owner_repo(self) -> tuple[str, str]:
        """Extract owner/repo from credentials base_url or env vars."""
        base_url = (self.credentials or {}).get("base_url", "") or ""
        m = re.search(r"/repos/([^/]+)/([^/]+)", base_url)
        if m:
            return m.group(1), m.group(2)
        owner = os.environ.get("GITHUB_OWNER", "")
        repo = os.environ.get("GITHUB_REPO", "")
        return owner, repo

    def _base_url(self) -> str:
        raw = (self.credentials or {}).get("base_url", "") or ""
        m = re.match(r"(https?://[^/]+)", raw)
        if m:
            return m.group(1)
        return _DEFAULT_BASE

    def _client(self) -> httpx.AsyncClient:
        if self._http_client is not None:
            return self._http_client
        token = (self.credentials or {}).get("api_key", "")
        return httpx.AsyncClient(
            base_url=self._base_url(),
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
            },
            timeout=30.0,
        )

    # -- dispatch ----------------------------------------------------------

    async def call(self, method: str, params: dict) -> dict:
        if not self.authenticated:
            raise HTTPException(status_code=401, detail=f"Not authenticated with {self.service_name}")
        dispatch = {
            "get_recent_commits": self._call_get_recent_commits,
            "get_pull_requests": self._call_get_pull_requests,
            "get_commit_diff": self._call_get_commit_diff,
        }
        handler = dispatch.get(method)
        if handler is None:
            raise ValueError(f"Unknown method: {method}")
        return await handler(params)

    # -- public methods ----------------------------------------------------

    async def get_recent_commits(self, since: str) -> list[Commit]:
        if not self.authenticated:
            raise HTTPException(status_code=401, detail=f"Not authenticated with {self.service_name}")
        owner, repo = self._owner_repo()
        client = self._client()
        try:
            params: dict = {}
            if since:
                params["since"] = since
            resp = await client.get(f"/repos/{owner}/{repo}/commits", params=params)
            raise_for_api_status(self.service_name, resp)
            data = resp.json()
            commits = []
            for item in data:
                commits.append(Commit(
                    sha=item["sha"][:7],
                    message=item["commit"]["message"].split("\n")[0],
                    author=item["commit"]["author"].get("name", "unknown"),
                    timestamp=datetime.fromisoformat(item["commit"]["author"]["date"].replace("Z", "+00:00")),
                    files_changed=[f["filename"] for f in item.get("files", [])],
                ))
            return commits
        finally:
            if self._http_client is None:
                await client.aclose()

    async def get_pull_requests(self, state: str = "open") -> list[PR]:
        if not self.authenticated:
            raise HTTPException(status_code=401, detail=f"Not authenticated with {self.service_name}")
        owner, repo = self._owner_repo()
        client = self._client()
        try:
            resp = await client.get(f"/repos/{owner}/{repo}/pulls", params={"state": state})
            raise_for_api_status(self.service_name, resp)
            data = resp.json()
            prs = []
            for item in data:
                prs.append(PR(
                    id=f"PR-{item['number']}",
                    title=item["title"],
                    author=item["user"]["login"],
                    state=item["state"],
                    created_at=datetime.fromisoformat(item["created_at"].replace("Z", "+00:00")),
                    updated_at=datetime.fromisoformat(item["updated_at"].replace("Z", "+00:00")),
                    reviewers=[r["login"] for r in item.get("requested_reviewers", [])],
                ))
            return prs
        finally:
            if self._http_client is None:
                await client.aclose()

    async def get_commit_diff(self, commit_sha: str) -> str:
        if not self.authenticated:
            raise HTTPException(status_code=401, detail=f"Not authenticated with {self.service_name}")
        owner, repo = self._owner_repo()
        client = self._client()
        try:
            resp = await client.get(
                f"/repos/{owner}/{repo}/commits/{commit_sha}",
                headers={"Accept": "application/vnd.github.v3.diff"},
            )
            raise_for_api_status(self.service_name, resp)
            return resp.text
        finally:
            if self._http_client is None:
                await client.aclose()

    # -- internal dispatch wrappers ----------------------------------------

    async def _call_get_recent_commits(self, params: dict) -> dict:
        commits = await self.get_recent_commits(params.get("since", ""))
        return {"commits": [c.model_dump() for c in commits]}

    async def _call_get_pull_requests(self, params: dict) -> dict:
        prs = await self.get_pull_requests(params.get("state", "open"))
        return {"pull_requests": [pr.model_dump() for pr in prs]}

    async def _call_get_commit_diff(self, params: dict) -> dict:
        diff = await self.get_commit_diff(params["commit_sha"])
        return {"diff": diff}
