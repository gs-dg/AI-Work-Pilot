"""Meeting Agent — LangGraph node that processes meeting transcripts.

Extracts action items (owner, deadline) and decisions from transcript text
using GeminiClient, optionally creates Jira tickets, and stores meeting
intelligence in the ContextEngine.
"""

import json
import re
from datetime import datetime, timezone
from uuid import uuid4

from backend.context_engine import ContextEngine
from backend.gemini_client import GeminiClient
from backend.mcp.jira_mcp import JiraMCP
from backend.models.meeting import ActionItem, MeetingIntelligence
from backend.models.mcp import TicketCreate


_EXTRACTION_PROMPT = (
    "Analyze the following meeting transcript and extract:\n"
    "1. A brief summary of the meeting\n"
    "2. A list of action items, each with a description, optional owner, and optional deadline\n"
    "3. A list of key decisions made\n"
    "4. A list of participants mentioned\n\n"
    "Return your response as valid JSON with this exact structure:\n"
    "{\n"
    '  "summary": "...",\n'
    '  "action_items": [{"description": "...", "owner": "...", "deadline": "..."}],\n'
    '  "decisions": ["..."],\n'
    '  "participants": ["..."]\n'
    "}\n\n"
    "If owner or deadline is not mentioned, use null for that field.\n"
    "Transcript:\n"
)

MIN_TRANSCRIPT_WORDS = 10


def _count_words(text: str) -> int:
    """Count words in text."""
    return len(text.split())


def _parse_gemini_response(raw_text: str) -> dict:
    """Parse the JSON response from Gemini, handling markdown code fences."""
    cleaned = raw_text.strip()
    # Strip markdown code fences if present
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return json.loads(cleaned)


def _build_meeting_intelligence(parsed: dict) -> MeetingIntelligence:
    """Build a MeetingIntelligence model from parsed Gemini JSON."""
    action_items = []
    for item in parsed.get("action_items", []):
        deadline = None
        if item.get("deadline"):
            try:
                deadline = datetime.fromisoformat(item["deadline"])
            except (ValueError, TypeError):
                pass
        action_items.append(ActionItem(
            description=item.get("description", ""),
            owner=item.get("owner") or None,
            deadline=deadline,
        ))

    return MeetingIntelligence(
        transcript_id=str(uuid4()),
        summary=parsed.get("summary", ""),
        action_items=action_items,
        decisions=parsed.get("decisions", []),
        participants=parsed.get("participants", []),
        meeting_date=datetime.now(timezone.utc),
    )


async def _create_jira_tickets(
    meeting_intel: MeetingIntelligence,
    jira_mcp: JiraMCP,
) -> MeetingIntelligence:
    """Create Jira tickets for action items that have both owner AND description non-empty."""
    updated_items = []
    for item in meeting_intel.action_items:
        if item.owner and item.owner.strip() and item.description and item.description.strip():
            try:
                ticket = await jira_mcp.create_ticket(TicketCreate(
                    title=item.description,
                    description=item.description,
                    assignee=item.owner,
                ))
                item = item.model_copy(update={"jira_ticket_id": ticket.id})
            except Exception:
                pass  # Jira ticket creation is best-effort
        updated_items.append(item)
    return meeting_intel.model_copy(update={"action_items": updated_items})


async def _store_meeting_intelligence(
    meeting_intel: MeetingIntelligence,
    context_engine: ContextEngine,
) -> None:
    """Store meeting intelligence summary in ChromaDB."""
    doc_text = (
        f"Meeting summary: {meeting_intel.summary}\n"
        f"Action items: {', '.join(ai.description for ai in meeting_intel.action_items)}\n"
        f"Decisions: {', '.join(meeting_intel.decisions)}"
    )
    context_engine.store(doc_text, {
        "source_type": "meeting",
        "timestamp": (meeting_intel.meeting_date or datetime.now(timezone.utc)).isoformat(),
        "related_users": meeting_intel.participants,
        "related_tickets": [
            ai.jira_ticket_id
            for ai in meeting_intel.action_items
            if ai.jira_ticket_id
        ],
    })


async def Meeting_Agent(
    state: dict,
    gemini_client: GeminiClient | None = None,
    jira_mcp: JiraMCP | None = None,
    context_engine: ContextEngine | None = None,
) -> dict:
    """LangGraph node: process a meeting transcript and produce MeetingIntelligence.

    Parameters
    ----------
    state : dict
        The current CopilotState. Must contain ``input_data.transcript``.
    gemini_client : GeminiClient for extraction (optional).
    jira_mcp : JiraMCP for ticket creation (optional).
    context_engine : ContextEngine for storing the result (optional).

    Returns
    -------
    dict
        Updated state with ``meeting_intelligence`` or ``errors``.
    """
    errors = list(state.get("errors", []))
    input_data = state.get("input_data", {})
    transcript = input_data.get("transcript", "")

    # --- Short transcript rejection ---
    if _count_words(transcript) < MIN_TRANSCRIPT_WORDS:
        errors.append("Transcript too short: must contain at least 10 words")
        return {**state, "errors": errors, "meeting_intelligence": None}

    # --- Extract meeting intelligence via Gemini ---
    if gemini_client is None:
        errors.append("GeminiClient not available")
        return {**state, "errors": errors, "meeting_intelligence": None}

    try:
        prompt = _EXTRACTION_PROMPT + transcript
        response = await gemini_client.generate(prompt)
        raw_text = response.text
        parsed = _parse_gemini_response(raw_text)
        meeting_intel = _build_meeting_intelligence(parsed)
    except Exception as exc:
        errors.append(f"Failed to extract meeting intelligence: {exc}")
        return {**state, "errors": errors, "meeting_intelligence": None}

    # --- Jira ticket creation gating ---
    if jira_mcp is not None:
        meeting_intel = await _create_jira_tickets(meeting_intel, jira_mcp)

    # --- Store in ChromaDB ---
    if context_engine is not None:
        try:
            await _store_meeting_intelligence(meeting_intel, context_engine)
        except Exception:
            pass  # Storage failure is non-critical

    return {**state, "meeting_intelligence": meeting_intel, "errors": errors}
