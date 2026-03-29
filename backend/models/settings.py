"""Settings and MCP credentials data models."""

from pydantic import BaseModel


class MCPCredentials(BaseModel):
    service: str
    api_key: str | None = None
    base_url: str | None = None
    email: str | None = None  # For Jira Basic Auth (email:token)
    authenticated: bool = False


class ValidationResult(BaseModel):
    service: str
    valid: bool
    error_message: str | None = None


class Settings(BaseModel):
    user_id: str
    mcp_credentials: list[MCPCredentials] = []
    validation_errors: dict[str, str] = {}  # service name → error message
