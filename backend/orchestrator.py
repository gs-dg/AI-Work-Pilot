"""Agent Orchestrator — LangGraph StateGraph that coordinates agent execution.

Provides:
- CopilotState TypedDict for shared state across agents
- StateGraph with nodes: route, activity_agent, meeting_agent, standup_agent,
  insight_agent, context_query, respond
- Orchestrator class wrapping the graph with per-session conversation state,
  dependency ordering, and partial-result handling on agent failure
"""

from __future__ import annotations

from typing import TypedDict

import httpx
from langgraph.graph import END, StateGraph

from backend.agents.activity_agent import Activity_Agent
from backend.agents.meeting_agent import Meeting_Agent
from backend.agents.standup_agent import Standup_Agent
from backend.agents.insight_agent import Insight_Agent
from backend.context_engine import ContextEngine
from backend.gemini_client import GeminiClient
from backend.mcp.git_mcp import GitMCP
from backend.mcp.jira_mcp import JiraMCP
from backend.mcp.slack_mcp import SlackMCP
from backend.mcp.calendar_mcp import CalendarMCP
from backend.models.activity import ActivitySummary
from backend.models.meeting import MeetingIntelligence
from backend.models.standup import StandupReport
from backend.models.insights import InsightAlert
from backend.models.settings import Settings


# ---------------------------------------------------------------------------
# CopilotState
# ---------------------------------------------------------------------------

class CopilotState(TypedDict, total=False):
    user_id: str
    request_type: str  # "activity" | "standup" | "meeting" | "insight" | "chat"
    input_data: dict
    activity_summary: ActivitySummary | None
    meeting_intelligence: MeetingIntelligence | None
    standup_report: StandupReport | None
    insight_alerts: list[InsightAlert]
    chat_response: str | None
    errors: list[str]
    context_docs: list[dict]


# ---------------------------------------------------------------------------
# Routing logic
# ---------------------------------------------------------------------------

# Maps request_type → ordered list of agent node names to execute
_ROUTE_MAP: dict[str, list[str]] = {
    "activity": ["activity_agent"],
    "meeting": ["meeting_agent"],
    "standup": ["activity_agent", "standup_agent"],  # activity first
    "insight": ["insight_agent"],
    "chat": ["context_query"],
}


def route_request(state: CopilotState) -> str:
    """Determine the first agent node to execute based on *request_type*.

    Returns the name of the next node in the graph.
    """
    request_type = state.get("request_type", "")
    agents = _ROUTE_MAP.get(request_type, [])
    if agents:
        return agents[0]
    return "respond"


# ---------------------------------------------------------------------------
# Node wrappers — thin adapters that call the real agent functions
# with the dependencies held by the Orchestrator instance.
# These are replaced at graph-build time by the Orchestrator.
# ---------------------------------------------------------------------------


def _default_node(state: CopilotState) -> CopilotState:
    """Placeholder node — replaced by Orchestrator at build time."""
    return state  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# Graph builder
# ---------------------------------------------------------------------------


def build_graph() -> StateGraph:
    """Create and return an *uncompiled* StateGraph with all nodes and edges.

    The caller is expected to compile the graph via ``graph.compile()``.
    """
    graph = StateGraph(CopilotState)

    # Add nodes (placeholders — Orchestrator replaces them)
    graph.add_node("route", _default_node)
    graph.add_node("activity_agent", _default_node)
    graph.add_node("meeting_agent", _default_node)
    graph.add_node("standup_agent", _default_node)
    graph.add_node("insight_agent", _default_node)
    graph.add_node("context_query", _default_node)
    graph.add_node("respond", _default_node)

    # Entry point
    graph.set_entry_point("route")

    # Conditional edges from route
    graph.add_conditional_edges(
        "route",
        route_request,
        {
            "activity_agent": "activity_agent",
            "meeting_agent": "meeting_agent",
            "standup_agent": "standup_agent",  # won't happen — standup routes to activity first
            "insight_agent": "insight_agent",
            "context_query": "context_query",
            "respond": "respond",
        },
    )

    # Agent → next step edges
    graph.add_edge("activity_agent", "respond")  # default; overridden for standup
    graph.add_edge("meeting_agent", "respond")
    graph.add_edge("standup_agent", "respond")
    graph.add_edge("insight_agent", "respond")
    graph.add_edge("context_query", "respond")
    graph.add_edge("respond", END)

    return graph


# ---------------------------------------------------------------------------
# Orchestrator class
# ---------------------------------------------------------------------------


class Orchestrator:
    """High-level wrapper around the LangGraph StateGraph.

    Holds references to MCP servers, GeminiClient, and ContextEngine so that
    agent nodes can receive their dependencies at invocation time.

    Maintains per-session conversation history for chat follow-ups.
    """

    def __init__(
        self,
        *,
        git_mcp: GitMCP | None = None,
        jira_mcp: JiraMCP | None = None,
        slack_mcp: SlackMCP | None = None,
        calendar_mcp: CalendarMCP | None = None,
        gemini_client: GeminiClient | None = None,
        context_engine: ContextEngine | None = None,
        settings_store: dict[str, Settings] | None = None,
    ) -> None:
        self.git_mcp = git_mcp
        self.jira_mcp = jira_mcp
        self.slack_mcp = slack_mcp
        self.calendar_mcp = calendar_mcp
        self.gemini_client = gemini_client
        self.context_engine = context_engine
        self._settings_store = settings_store

        # Per-session conversation history: session_id → list of (question, answer)
        self._sessions: dict[str, list[dict]] = {}

    # ------------------------------------------------------------------
    # Agent node implementations (called inside the graph)
    # ------------------------------------------------------------------

    async def _run_activity_agent(self, state: CopilotState) -> CopilotState:
        """Execute Activity_Agent with dependencies, handling failures."""
        errors = list(state.get("errors", []))
        try:
            result = await Activity_Agent(
                state,
                git_mcp=self.git_mcp,
                jira_mcp=self.jira_mcp,
                calendar_mcp=self.calendar_mcp,
                gemini_client=self.gemini_client,
                context_engine=self.context_engine,
            )
            return result  # type: ignore[return-value]
        except Exception as exc:
            errors.append(f"activity_agent failed: {exc}")
            return {**state, "errors": errors}  # type: ignore[return-value]

    async def _run_meeting_agent(self, state: CopilotState) -> CopilotState:
        """Execute Meeting_Agent with dependencies, handling failures."""
        errors = list(state.get("errors", []))
        try:
            result = await Meeting_Agent(
                state,
                gemini_client=self.gemini_client,
                jira_mcp=self.jira_mcp,
                context_engine=self.context_engine,
            )
            return result  # type: ignore[return-value]
        except Exception as exc:
            errors.append(f"meeting_agent failed: {exc}")
            return {**state, "errors": errors}  # type: ignore[return-value]

    async def _run_standup_agent(self, state: CopilotState) -> CopilotState:
        """Execute Standup_Agent with dependencies, handling failures."""
        errors = list(state.get("errors", []))
        try:
            result = await Standup_Agent(
                state,
                gemini_client=self.gemini_client,
            )
            return result  # type: ignore[return-value]
        except Exception as exc:
            errors.append(f"standup_agent failed: {exc}")
            return {**state, "errors": errors}  # type: ignore[return-value]

    async def _run_insight_agent(self, state: CopilotState) -> CopilotState:
        """Execute Insight_Agent with dependencies, handling failures."""
        errors = list(state.get("errors", []))
        try:
            result = await Insight_Agent(
                state,
                git_mcp=self.git_mcp,
                jira_mcp=self.jira_mcp,
                slack_mcp=self.slack_mcp,
                context_engine=self.context_engine,
            )
            return result  # type: ignore[return-value]
        except Exception as exc:
            errors.append(f"insight_agent failed: {exc}")
            return {**state, "errors": errors}  # type: ignore[return-value]

    async def _run_context_query(self, state: CopilotState) -> CopilotState:
        """Execute a context query for chat requests, handling failures."""
        errors = list(state.get("errors", []))
        input_data = state.get("input_data", {})
        question = input_data.get("question", "")
        session_id = input_data.get("session_id", "")

        # Retrieve conversation history for this session
        history = self._sessions.get(session_id, [])

        # Build context from ContextEngine
        context_docs: list[dict] = []
        if self.context_engine is not None:
            try:
                docs = self.context_engine.query(question, n_results=5)
                context_docs = [
                    {"id": d.id, "content": d.content, "source_type": d.source_type}
                    for d in docs
                ]
            except Exception as exc:
                errors.append(f"context_query failed: {exc}")

        # Generate chat response via Gemini
        chat_response: str | None = None
        if self.gemini_client is not None:
            try:
                # Build prompt with history and context
                prompt_parts = []
                if history:
                    prompt_parts.append("Previous conversation:")
                    for turn in history:
                        prompt_parts.append(f"Q: {turn['question']}")
                        prompt_parts.append(f"A: {turn['answer']}")
                if context_docs:
                    prompt_parts.append("Relevant context:")
                    for doc in context_docs:
                        prompt_parts.append(f"- {doc['content']}")
                prompt_parts.append(f"Question: {question}")
                prompt = "\n".join(prompt_parts)
                response = await self.gemini_client.generate(prompt)
                chat_response = response.text
            except Exception as exc:
                errors.append(f"context_query failed: {exc}")

        if chat_response is None and not errors:
            if self.gemini_client is None:
                chat_response = "LLM API key is not configured. Please add your Gemini API key in Settings to enable chat."
            else:
                chat_response = "No matching context was found. Try refining your question."
        elif chat_response is None and errors:
            # Surface the error to the user instead of returning empty
            last_error = errors[-1] if errors else "Unknown error"
            if "429" in str(last_error) or "RESOURCE_EXHAUSTED" in str(last_error) or "quota" in str(last_error).lower():
                chat_response = "Gemini API quota exceeded. Please wait a moment and try again, or check your plan at https://ai.google.dev/gemini-api/docs/rate-limits"
            else:
                chat_response = f"Sorry, I encountered an error processing your request. Please try again. ({last_error})"

        # Store in session history
        if session_id and chat_response:
            if session_id not in self._sessions:
                self._sessions[session_id] = []
            self._sessions[session_id].append({
                "question": question,
                "answer": chat_response,
            })

        return {
            **state,
            "chat_response": chat_response,
            "context_docs": context_docs,
            "errors": errors,
        }  # type: ignore[return-value]

    def _respond(self, state: CopilotState) -> CopilotState:
        """Terminal node — pass state through unchanged."""
        return state

    # ------------------------------------------------------------------
    # Route node
    # ------------------------------------------------------------------

    def _route_node(self, state: CopilotState) -> CopilotState:
        """Entry node — initialise error/result fields if missing."""
        defaults: dict = {
            "errors": state.get("errors", []),
            "activity_summary": state.get("activity_summary"),
            "meeting_intelligence": state.get("meeting_intelligence"),
            "standup_report": state.get("standup_report"),
            "insight_alerts": state.get("insight_alerts", []),
            "chat_response": state.get("chat_response"),
            "context_docs": state.get("context_docs", []),
        }
        return {**state, **defaults}  # type: ignore[return-value]

    # ------------------------------------------------------------------
    # Credential wiring
    # ------------------------------------------------------------------

    def _wire_credentials(self, user_id: str) -> None:
        """Read credentials from settings store and instantiate MCP servers.

        Only creates servers for services with a non-empty, authenticated api_key.
        If no settings store is configured or user has no settings, MCP servers
        remain as-is (allows constructor-injected servers for testing).
        """
        if self._settings_store is None:
            return
        settings = self._settings_store.get(user_id)
        if settings is None:
            return

        cred_map = {c.service.lower(): c for c in settings.mcp_credentials}

        git_cred = cred_map.get("git")
        if git_cred and git_cred.api_key and git_cred.api_key.strip() and git_cred.authenticated:
            base_url = git_cred.base_url or "https://api.github.com"
            client = httpx.AsyncClient(
                base_url=base_url.split("/repos/")[0] if "/repos/" in base_url else "https://api.github.com",
                headers={
                    "Authorization": f"Bearer {git_cred.api_key}",
                    "Accept": "application/vnd.github+json",
                },
            )
            self.git_mcp = GitMCP(
                credentials={"api_key": git_cred.api_key, "base_url": git_cred.base_url},
                http_client=client,
            )
            self.git_mcp.authenticated = True

        jira_cred = cred_map.get("jira")
        if jira_cred and jira_cred.api_key and jira_cred.api_key.strip() and jira_cred.authenticated:
            import base64
            token = base64.b64encode(f"{jira_cred.email or ''}:{jira_cred.api_key}".encode()).decode()
            client = httpx.AsyncClient(
                base_url=(jira_cred.base_url or "").rstrip("/"),
                headers={
                    "Authorization": f"Basic {token}",
                    "Content-Type": "application/json",
                },
            )
            self.jira_mcp = JiraMCP(
                credentials={"api_key": jira_cred.api_key, "email": jira_cred.email, "base_url": jira_cred.base_url},
                http_client=client,
            )
            self.jira_mcp.authenticated = True

        slack_cred = cred_map.get("slack")
        if slack_cred and slack_cred.api_key and slack_cred.api_key.strip() and slack_cred.authenticated:
            client = httpx.AsyncClient(
                base_url="https://slack.com/api",
                headers={"Authorization": f"Bearer {slack_cred.api_key}"},
            )
            self.slack_mcp = SlackMCP(
                credentials={"api_key": slack_cred.api_key},
                http_client=client,
            )
            self.slack_mcp.authenticated = True

        cal_cred = cred_map.get("calendar")
        if cal_cred and cal_cred.api_key and cal_cred.api_key.strip() and cal_cred.authenticated:
            client = httpx.AsyncClient(
                base_url="https://www.googleapis.com/calendar/v3",
                headers={"Authorization": f"Bearer {cal_cred.api_key}"},
            )
            self.calendar_mcp = CalendarMCP(
                credentials={"api_key": cal_cred.api_key},
                http_client=client,
            )
            self.calendar_mcp.authenticated = True

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def invoke(
        self,
        request_type: str,
        input_data: dict,
        user_id: str,
        session_id: str = "",
    ) -> CopilotState:
        """Run the orchestrator for a single request.

        Reads credentials from the settings store (if available) and
        instantiates MCP servers with those credentials before running agents.
        """
        # Wire credentials from settings store into MCP servers
        self._wire_credentials(user_id)

        state: CopilotState = {
            "user_id": user_id,
            "request_type": request_type,
            "input_data": {**input_data, "session_id": session_id},
            "activity_summary": None,
            "meeting_intelligence": None,
            "standup_report": None,
            "insight_alerts": [],
            "chat_response": None,
            "errors": [],
            "context_docs": [],
        }

        # Determine which agents to run in order
        agents = _ROUTE_MAP.get(request_type, [])

        for agent_name in agents:
            handler = self._get_agent_handler(agent_name)
            if handler is not None:
                try:
                    state = await handler(state)
                except Exception as exc:
                    errors = list(state.get("errors", []))
                    errors.append(f"{agent_name} failed: {exc}")
                    state = {**state, "errors": errors}  # type: ignore[assignment]

        return state

    def _get_agent_handler(self, name: str):
        """Return the async handler for a given agent node name."""
        handlers = {
            "activity_agent": self._run_activity_agent,
            "meeting_agent": self._run_meeting_agent,
            "standup_agent": self._run_standup_agent,
            "insight_agent": self._run_insight_agent,
            "context_query": self._run_context_query,
        }
        return handlers.get(name)

    def get_session_history(self, session_id: str) -> list[dict]:
        """Return conversation history for a session (for testing)."""
        return self._sessions.get(session_id, [])

    def clear_session(self, session_id: str) -> None:
        """Clear conversation history for a session."""
        self._sessions.pop(session_id, None)
