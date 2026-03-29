"""Property-based tests for the Agent Orchestrator.

Covers:
- Property 14: Orchestrator respects agent dependencies
- Property 15: Session state persistence across questions
- Property 16: Partial results on agent failure
"""

import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st

from backend.orchestrator import Orchestrator, CopilotState, _ROUTE_MAP
from backend.models.activity import ActivityEntry, ActivitySummary
from backend.models.enums import SourceType
from backend.models.standup import StandupReport


_PBT_SETTINGS = settings(
    max_examples=10,
    suppress_health_check=[HealthCheck.too_slow],
    deadline=None,
)

# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

_user_id_strategy = st.text(
    alphabet=st.characters(whitelist_categories=("Ll", "Nd")),
    min_size=3,
    max_size=10,
).filter(lambda s: s.strip() != "")

_session_id_strategy = st.text(
    alphabet=st.characters(whitelist_categories=("Ll", "Nd")),
    min_size=3,
    max_size=12,
).filter(lambda s: s.strip() != "")

_question_strategy = st.text(
    min_size=5,
    max_size=80,
).filter(lambda s: s.strip() != "")


# ===================================================================
# Property 14: Orchestrator respects agent dependencies
# Feature: ai-work-copilot, Property 14: Orchestrator respects agent dependencies
# ===================================================================


class TestOrchestratorDependencyProperty:
    """For any user request requiring multiple agents (e.g. standup requires
    activity data), the Orchestrator must execute prerequisite agents before
    dependent agents and pass intermediate results through the state graph."""

    @given(user_id=_user_id_strategy)
    @_PBT_SETTINGS
    def test_standup_executes_activity_first(self, user_id):
        """**Validates: Requirements 7.2**

        Standup requests must run activity_agent before standup_agent.
        We track execution order to verify the dependency is respected,
        and verify that the standup_agent receives the activity_summary
        produced by the activity_agent.
        """
        execution_order: list[str] = []
        captured_activity_summary = {}

        # Build a mock orchestrator that tracks call order
        orchestrator = Orchestrator()

        # Create a fake activity summary to be produced by activity_agent
        fake_summary = ActivitySummary(
            user_id=user_id,
            date=datetime.now(timezone.utc),
            entries=[
                ActivityEntry(
                    source=SourceType.COMMIT,
                    title="Fix bug",
                    description="Fixed a bug",
                    timestamp=datetime.now(timezone.utc),
                )
            ],
            warnings=[],
        )

        original_activity = orchestrator._run_activity_agent
        original_standup = orchestrator._run_standup_agent

        async def mock_activity(state):
            execution_order.append("activity_agent")
            return {**state, "activity_summary": fake_summary}

        async def mock_standup(state):
            execution_order.append("standup_agent")
            # Capture what activity_summary the standup agent sees
            captured_activity_summary["value"] = state.get("activity_summary")
            report = StandupReport(
                user_id=state.get("user_id", "unknown"),
                date=datetime.now(timezone.utc),
                yesterday=["Fix bug"],
                today=[],
                blockers=[],
            )
            return {**state, "standup_report": report}

        orchestrator._run_activity_agent = mock_activity
        orchestrator._run_standup_agent = mock_standup

        result = asyncio.run(orchestrator.invoke(
            request_type="standup",
            input_data={},
            user_id=user_id,
        ))

        # Verify execution order: activity before standup
        assert execution_order == ["activity_agent", "standup_agent"], (
            f"Expected activity_agent before standup_agent, got: {execution_order}"
        )

        # Verify intermediate result was passed through
        assert captured_activity_summary.get("value") is not None, (
            "standup_agent did not receive activity_summary from activity_agent"
        )
        assert captured_activity_summary["value"] == fake_summary

        # Verify final state has both results
        assert result.get("activity_summary") is not None
        assert result.get("standup_report") is not None

    @given(
        user_id=_user_id_strategy,
        request_type=st.sampled_from(list(_ROUTE_MAP.keys())),
    )
    @_PBT_SETTINGS
    def test_route_map_determines_agent_sequence(self, user_id, request_type):
        """**Validates: Requirements 7.2**

        For any request_type, the orchestrator must execute exactly the agents
        listed in _ROUTE_MAP in the specified order.
        """
        execution_order: list[str] = []

        orchestrator = Orchestrator()

        # Patch all agent handlers to just record their name
        async def make_tracker(name):
            async def tracker(state):
                execution_order.append(name)
                return state
            return tracker

        for agent_name in ["activity_agent", "meeting_agent", "standup_agent",
                           "insight_agent", "context_query"]:
            setattr(
                orchestrator,
                f"_run_{agent_name}",
                asyncio.run(make_tracker(agent_name)),
            )

        asyncio.run(orchestrator.invoke(
            request_type=request_type,
            input_data={"question": "test", "session_id": "s1"},
            user_id=user_id,
        ))

        expected = _ROUTE_MAP.get(request_type, [])
        assert execution_order == expected, (
            f"For request_type={request_type!r}, expected {expected}, got {execution_order}"
        )


# ===================================================================
# Property 15: Session state persistence across questions
# Feature: ai-work-copilot, Property 15: Session state persistence across questions
# ===================================================================


class TestSessionPersistenceProperty:
    """For any sequence of chat questions within the same session_id, the
    Orchestrator must maintain conversation context such that follow-up
    questions can reference information from earlier in the session."""

    @given(
        session_id=_session_id_strategy,
        questions=st.lists(_question_strategy, min_size=2, max_size=4),
    )
    @_PBT_SETTINGS
    def test_session_maintains_context_across_questions(self, session_id, questions):
        """**Validates: Requirements 7.3**"""
        orchestrator = Orchestrator()

        # Mock gemini_client to echo back the prompt (so we can verify history is included)
        mock_gemini = AsyncMock()
        call_prompts: list[str] = []

        async def fake_generate(prompt):
            call_prompts.append(prompt)
            resp = AsyncMock()
            resp.text = f"Answer to: {prompt[-50:]}"
            return resp

        mock_gemini.generate = AsyncMock(side_effect=fake_generate)
        orchestrator.gemini_client = mock_gemini

        for i, question in enumerate(questions):
            result = asyncio.run(orchestrator.invoke(
                request_type="chat",
                input_data={"question": question},
                user_id="testuser",
                session_id=session_id,
            ))

            # After each question, session history should grow
            history = orchestrator.get_session_history(session_id)
            assert len(history) == i + 1, (
                f"After {i + 1} questions, expected {i + 1} history entries, got {len(history)}"
            )
            assert history[i]["question"] == question

        # For the last question, the prompt should contain previous Q&A
        if len(questions) >= 2:
            last_prompt = call_prompts[-1]
            # The first question should appear in the prompt for the last question
            assert questions[0] in last_prompt, (
                f"Expected first question {questions[0]!r} in prompt for follow-up"
            )

    @given(
        session_a=_session_id_strategy,
        session_b=_session_id_strategy,
        question=_question_strategy,
    )
    @_PBT_SETTINGS
    def test_different_sessions_are_isolated(self, session_a, session_b, question):
        """**Validates: Requirements 7.3**

        Different session_ids must have independent conversation histories.
        """
        # Ensure distinct sessions
        if session_a == session_b:
            session_b = session_b + "_other"

        orchestrator = Orchestrator()

        mock_gemini = AsyncMock()
        resp = AsyncMock()
        resp.text = "mock answer"
        mock_gemini.generate = AsyncMock(return_value=resp)
        orchestrator.gemini_client = mock_gemini

        # Send a question to session_a
        asyncio.run(orchestrator.invoke(
            request_type="chat",
            input_data={"question": question},
            user_id="testuser",
            session_id=session_a,
        ))

        # session_b should have no history
        assert len(orchestrator.get_session_history(session_b)) == 0
        assert len(orchestrator.get_session_history(session_a)) == 1


# ===================================================================
# Property 16: Partial results on agent failure
# Feature: ai-work-copilot, Property 16: Partial results on agent failure
# ===================================================================


class TestPartialResultOnFailureProperty:
    """For any agent execution that encounters an unrecoverable error, the
    Orchestrator must return results from all agents that succeeded, plus an
    errors list entry describing which agent failed and why."""

    @given(user_id=_user_id_strategy)
    @_PBT_SETTINGS
    def test_activity_failure_still_returns_errors(self, user_id):
        """**Validates: Requirements 7.4**

        If activity_agent fails, the error is recorded and the orchestrator
        still returns a result with the errors list populated.
        """
        orchestrator = Orchestrator()

        async def failing_activity(state):
            raise RuntimeError("Git MCP exploded")

        orchestrator._run_activity_agent = failing_activity

        result = asyncio.run(orchestrator.invoke(
            request_type="activity",
            input_data={},
            user_id=user_id,
        ))

        # Should have an error recorded
        assert len(result.get("errors", [])) > 0
        assert any("activity_agent" in e for e in result["errors"])

    @given(user_id=_user_id_strategy)
    @_PBT_SETTINGS
    def test_standup_with_activity_failure_still_runs_standup(self, user_id):
        """**Validates: Requirements 7.4**

        If activity_agent fails during a standup request, the standup_agent
        should still execute (producing a possibly empty report) and the
        activity_agent error should be in the errors list.
        """
        orchestrator = Orchestrator()
        standup_executed = {"value": False}

        async def failing_activity(state):
            raise RuntimeError("Activity collection failed")

        async def mock_standup(state):
            standup_executed["value"] = True
            report = StandupReport(
                user_id=state.get("user_id", "unknown"),
                date=datetime.now(timezone.utc),
                yesterday=[],
                today=[],
                blockers=[],
            )
            return {**state, "standup_report": report}

        orchestrator._run_activity_agent = failing_activity
        orchestrator._run_standup_agent = mock_standup

        result = asyncio.run(orchestrator.invoke(
            request_type="standup",
            input_data={},
            user_id=user_id,
        ))

        # Activity error should be recorded
        assert any("activity_agent" in e for e in result.get("errors", []))

        # Standup should still have executed
        assert standup_executed["value"] is True

        # Standup report should be present (partial result)
        assert result.get("standup_report") is not None

    @given(
        user_id=_user_id_strategy,
        request_type=st.sampled_from(["activity", "meeting", "insight"]),
    )
    @_PBT_SETTINGS
    def test_agent_failure_produces_error_entry(self, user_id, request_type):
        """**Validates: Requirements 7.4**

        For any single-agent request type, if the agent raises an exception,
        the errors list must contain an entry naming the failed agent.
        """
        orchestrator = Orchestrator()

        agent_name = _ROUTE_MAP[request_type][0]

        async def failing_handler(state):
            raise ValueError(f"Simulated failure in {agent_name}")

        setattr(orchestrator, f"_run_{agent_name}", failing_handler)

        result = asyncio.run(orchestrator.invoke(
            request_type=request_type,
            input_data={"transcript": "enough words for the meeting agent to be happy with ten words here"},
            user_id=user_id,
        ))

        errors = result.get("errors", [])
        assert len(errors) > 0, "Expected at least one error entry"
        assert any(agent_name in e for e in errors), (
            f"Expected error naming '{agent_name}', got: {errors}"
        )
