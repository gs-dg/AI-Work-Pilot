"""Credential validator — concurrent validation of MCP service credentials.

Makes lightweight test API calls to verify each service's credentials are valid.
Distinguishes auth failures (401/403) from network errors (timeout/connection).
"""

from __future__ import annotations

import asyncio
import base64

import httpx

from backend.models.settings import MCPCredentials, ValidationResult

# Timeout for each validation request (seconds)
_VALIDATION_TIMEOUT = 10.0


async def _validate_github(cred: MCPCredentials) -> ValidationResult:
    """Validate GitHub credentials by calling GET /user."""
    base = (cred.base_url or "https://api.github.com").rstrip("/")
    # Strip /repos/owner/repo suffix if present
    if "/repos/" in base:
        base = base.split("/repos/")[0]
    url = f"{base}/user"
    headers = {
        "Authorization": f"Bearer {cred.api_key}",
        "Accept": "application/vnd.github+json",
    }
    try:
        async with httpx.AsyncClient(timeout=_VALIDATION_TIMEOUT) as client:
            resp = await client.get(url, headers=headers)
        if resp.is_success:
            return ValidationResult(service=cred.service, valid=True)
        if resp.status_code in (401, 403):
            return ValidationResult(
                service=cred.service, valid=False,
                error_message="Authentication failed — check your GitHub token",
            )
        return ValidationResult(
            service=cred.service, valid=False,
            error_message=f"Unexpected response (HTTP {resp.status_code})",
        )
    except httpx.TimeoutException:
        return ValidationResult(
            service=cred.service, valid=False,
            error_message="Connection to GitHub timed out — try again later",
        )
    except (httpx.ConnectError, httpx.NetworkError, OSError):
        return ValidationResult(
            service=cred.service, valid=False,
            error_message="Could not reach GitHub — check your network connection",
        )


async def _validate_jira(cred: MCPCredentials) -> ValidationResult:
    """Validate Jira credentials by calling GET /rest/api/3/myself."""
    base = (cred.base_url or "").rstrip("/")
    if not base:
        return ValidationResult(
            service=cred.service, valid=False,
            error_message="Jira base URL is required",
        )
    url = f"{base}/rest/api/3/myself"
    token = base64.b64encode(f"{cred.email or ''}:{cred.api_key}".encode()).decode()
    headers = {
        "Authorization": f"Basic {token}",
        "Content-Type": "application/json",
    }
    try:
        async with httpx.AsyncClient(timeout=_VALIDATION_TIMEOUT) as client:
            resp = await client.get(url, headers=headers)
        if resp.is_success:
            return ValidationResult(service=cred.service, valid=True)
        if resp.status_code in (401, 403):
            return ValidationResult(
                service=cred.service, valid=False,
                error_message="Authentication failed — check your Jira email and API token",
            )
        return ValidationResult(
            service=cred.service, valid=False,
            error_message=f"Unexpected response (HTTP {resp.status_code})",
        )
    except httpx.TimeoutException:
        return ValidationResult(
            service=cred.service, valid=False,
            error_message="Connection to Jira timed out — try again later",
        )
    except (httpx.ConnectError, httpx.NetworkError, OSError):
        return ValidationResult(
            service=cred.service, valid=False,
            error_message="Could not reach Jira — check your network connection",
        )


async def _validate_slack(cred: MCPCredentials) -> ValidationResult:
    """Validate Slack credentials by calling POST auth.test."""
    url = "https://slack.com/api/auth.test"
    headers = {"Authorization": f"Bearer {cred.api_key}"}
    try:
        async with httpx.AsyncClient(timeout=_VALIDATION_TIMEOUT) as client:
            resp = await client.post(url, headers=headers)
        if resp.is_success:
            data = resp.json()
            if data.get("ok"):
                return ValidationResult(service=cred.service, valid=True)
            return ValidationResult(
                service=cred.service, valid=False,
                error_message=f"Slack auth failed — {data.get('error', 'invalid_auth')}",
            )
        if resp.status_code in (401, 403):
            return ValidationResult(
                service=cred.service, valid=False,
                error_message="Authentication failed — check your Slack bot token",
            )
        return ValidationResult(
            service=cred.service, valid=False,
            error_message=f"Unexpected response (HTTP {resp.status_code})",
        )
    except httpx.TimeoutException:
        return ValidationResult(
            service=cred.service, valid=False,
            error_message="Connection to Slack timed out — try again later",
        )
    except (httpx.ConnectError, httpx.NetworkError, OSError):
        return ValidationResult(
            service=cred.service, valid=False,
            error_message="Could not reach Slack — check your network connection",
        )


async def _validate_calendar(cred: MCPCredentials) -> ValidationResult:
    """Validate Google Calendar credentials by calling GET /calendars/primary."""
    url = "https://www.googleapis.com/calendar/v3/calendars/primary"
    headers = {"Authorization": f"Bearer {cred.api_key}"}
    try:
        async with httpx.AsyncClient(timeout=_VALIDATION_TIMEOUT) as client:
            resp = await client.get(url, headers=headers)
        if resp.is_success:
            return ValidationResult(service=cred.service, valid=True)
        if resp.status_code in (401, 403):
            return ValidationResult(
                service=cred.service, valid=False,
                error_message="Authentication failed — check your Google Calendar token",
            )
        return ValidationResult(
            service=cred.service, valid=False,
            error_message=f"Unexpected response (HTTP {resp.status_code})",
        )
    except httpx.TimeoutException:
        return ValidationResult(
            service=cred.service, valid=False,
            error_message="Connection to Google Calendar timed out — try again later",
        )
    except (httpx.ConnectError, httpx.NetworkError, OSError):
        return ValidationResult(
            service=cred.service, valid=False,
            error_message="Could not reach Google Calendar — check your network connection",
        )


# Service name → validator function mapping
_VALIDATORS: dict[str, object] = {
    "git": _validate_github,
    "jira": _validate_jira,
    "slack": _validate_slack,
    "calendar": _validate_calendar,
}


async def validate_credentials(
    credentials: list[MCPCredentials],
) -> list[ValidationResult]:
    """Validate all credentials concurrently. Returns per-service results.

    Only validates credentials that have a non-empty api_key.
    Skips services with no known validator.
    """
    tasks = []
    for cred in credentials:
        if not cred.api_key or not cred.api_key.strip():
            continue
        validator = _VALIDATORS.get(cred.service.lower())
        if validator is not None:
            tasks.append(validator(cred))

    if not tasks:
        return []

    results = await asyncio.gather(*tasks, return_exceptions=True)

    final: list[ValidationResult] = []
    for r in results:
        if isinstance(r, ValidationResult):
            final.append(r)
        elif isinstance(r, Exception):
            # Unexpected error during validation
            final.append(ValidationResult(
                service="unknown", valid=False,
                error_message=f"Validation error: {r}",
            ))
    return final
