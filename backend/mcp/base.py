"""Base MCP server class with authentication, call dispatch, and retry logic."""

from __future__ import annotations

import httpx
from fastapi import HTTPException


class APIError(Exception):
    """Raised when an external API call fails with a non-transient error."""

    def __init__(self, service: str, status_code: int, message: str, body: str = ""):
        self.service = service
        self.status_code = status_code
        self.body = body
        super().__init__(f"[{service}] HTTP {status_code}: {message}")


def raise_for_api_status(service: str, response: httpx.Response) -> None:
    """Check an httpx response and raise APIError for non-transient errors.

    - 401/403 → auth failure (do not retry)
    - 429 → rate limited (do not retry), includes Retry-After if present
    - 5xx → raises generic Exception so _is_transient catches it for retry
    - Other 4xx → APIError with status and body excerpt
    """
    if response.is_success:
        return

    code = response.status_code
    body_excerpt = response.text[:300] if response.text else ""

    if code in (401, 403):
        raise APIError(service, code, "Authentication failed", body_excerpt)

    if code == 429:
        retry_after = response.headers.get("Retry-After", "unknown")
        raise APIError(
            service, code, f"Rate limited (Retry-After: {retry_after})", body_excerpt
        )

    if 500 <= code < 600:
        # Let _is_transient / call_with_retry handle these
        raise Exception(f"[{service}] HTTP {code}: {body_excerpt}")

    # Other client errors
    raise APIError(service, code, f"Request failed", body_excerpt)


class MCPServer:
    """Base class for all MCP servers.

    Provides authentication, abstract call dispatch, and retry-on-transient-error logic.
    """

    def __init__(self, credentials: dict | None = None, http_client: httpx.AsyncClient | None = None):
        self.credentials = credentials
        self.authenticated = False
        self._http_client = http_client

    @property
    def service_name(self) -> str:
        """Return the class name as the service identifier."""
        return self.__class__.__name__

    async def authenticate(self) -> bool:
        """Authenticate using stored credentials.

        Raises HTTPException 401 with service name if credentials are missing or empty.
        """
        if not self.credentials:
            raise HTTPException(
                status_code=401,
                detail=f"Authentication failed for {self.service_name}: missing credentials",
            )
        self.authenticated = True
        return True

    async def call(self, method: str, params: dict) -> dict:
        """Dispatch a method call. Must be overridden by subclasses."""
        raise NotImplementedError(
            f"{self.service_name} does not implement call()"
        )

    async def call_with_retry(
        self, method: str, params: dict, max_retries: int = 1
    ) -> dict:
        """Call with retry on transient errors.

        Transient errors: ConnectionError, TimeoutError, or any exception
        whose message contains a 5xx-like status code.
        """
        last_error: Exception | None = None
        for attempt in range(1 + max_retries):
            try:
                return await self.call(method, params)
            except (ConnectionError, TimeoutError) as exc:
                last_error = exc
            except Exception as exc:
                if _is_transient(exc):
                    last_error = exc
                else:
                    raise
        # All retries exhausted — re-raise the last transient error
        raise last_error  # type: ignore[misc]


def _is_transient(exc: Exception) -> bool:
    """Return True if the exception looks like a transient / 5xx error."""
    msg = str(exc)
    return any(code in msg for code in ("500", "502", "503", "504"))
