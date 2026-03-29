"""MCP Server Layer — unified tool access to external services."""

from backend.mcp.base import MCPServer
from backend.mcp.git_mcp import GitMCP
from backend.mcp.jira_mcp import JiraMCP
from backend.mcp.slack_mcp import SlackMCP
from backend.mcp.calendar_mcp import CalendarMCP

__all__ = [
    "MCPServer",
    "GitMCP",
    "JiraMCP",
    "SlackMCP",
    "CalendarMCP",
]
