"""Unit tests for the Context Engine (ChromaDB vector storage and retrieval).

Covers store/retrieve round-trip, metadata handling, filtered retrieval,
result limits, similarity ranking, ChromaDB unavailability, and empty results.
"""

from datetime import datetime
from unittest.mock import patch, MagicMock

import pytest
from fastapi import HTTPException

from backend.context_engine import ContextEngine
from backend.models.context import ContextDoc
from backend.models.enums import SourceType


# ===================================================================
# Fixtures
# ===================================================================

@pytest.fixture()
def engine():
    """Create an in-memory ContextEngine with a unique collection per test."""
    eng = ContextEngine(path=None)
    # Delete and recreate the collection to ensure isolation between tests
    eng.client.delete_collection("work_context")
    eng.collection = eng.client.get_or_create_collection(name="work_context")
    return eng


def _make_metadata(
    source_type: str = "commit",
    timestamp: str = "2025-01-15T10:00:00",
    related_users: list[str] | None = None,
    related_tickets: list[str] | None = None,
) -> dict:
    return {
        "source_type": source_type,
        "timestamp": timestamp,
        "related_users": related_users or [],
        "related_tickets": related_tickets or [],
    }


# ===================================================================
# 1. Store and Retrieve Round-Trip
# ===================================================================

class TestStoreAndRetrieve:
    """Store a document and retrieve it by querying its content."""

    def test_store_returns_doc_id(self, engine):
        doc_id = engine.store("Fix auth bug in login flow", _make_metadata())
        assert isinstance(doc_id, str)
        assert len(doc_id) > 0

    def test_round_trip_returns_stored_content(self, engine):
        content = "Implemented caching layer for API responses"
        engine.store(content, _make_metadata())
        results = engine.query(content, n_results=1)
        assert len(results) >= 1
        assert results[0].content == content

    def test_round_trip_preserves_source_type(self, engine):
        engine.store("Sprint planning notes", _make_metadata(source_type="meeting"))
        results = engine.query("Sprint planning notes", n_results=1)
        assert results[0].source_type == SourceType.MEETING


# ===================================================================
# 2. Metadata Handling
# ===================================================================

class TestMetadataHandling:
    """Verify metadata is stored and retrieved correctly."""

    def test_source_type_preserved(self, engine):
        engine.store("PR review feedback", _make_metadata(source_type="pull_request"))
        results = engine.query("PR review feedback", n_results=1)
        assert results[0].source_type == SourceType.PR

    def test_timestamp_preserved(self, engine):
        ts = "2025-06-01T14:30:00"
        engine.store("Daily standup summary", _make_metadata(timestamp=ts))
        results = engine.query("Daily standup summary", n_results=1)
        assert results[0].timestamp == datetime.fromisoformat(ts)

    def test_related_users_preserved(self, engine):
        engine.store(
            "Code review discussion",
            _make_metadata(related_users=["alice", "bob"]),
        )
        results = engine.query("Code review discussion", n_results=1)
        assert "alice" in results[0].related_users
        assert "bob" in results[0].related_users

    def test_related_tickets_preserved(self, engine):
        engine.store(
            "Bug fix for WORK-42",
            _make_metadata(related_tickets=["WORK-42", "WORK-43"]),
        )
        results = engine.query("Bug fix for WORK-42", n_results=1)
        assert "WORK-42" in results[0].related_tickets
        assert "WORK-43" in results[0].related_tickets

    def test_empty_related_users_returns_empty_list(self, engine):
        engine.store("Solo commit", _make_metadata(related_users=[]))
        results = engine.query("Solo commit", n_results=1)
        assert results[0].related_users == []

    def test_empty_related_tickets_returns_empty_list(self, engine):
        engine.store("No ticket commit", _make_metadata(related_tickets=[]))
        results = engine.query("No ticket commit", n_results=1)
        assert results[0].related_tickets == []


# ===================================================================
# 3. Filtered Retrieval
# ===================================================================

class TestFilteredRetrieval:
    """Verify filtering by source_type, date_range, and user."""

    def test_filter_by_source_type(self, engine):
        engine.store("Git commit alpha", _make_metadata(source_type="commit"))
        engine.store("Meeting notes beta", _make_metadata(source_type="meeting"))
        results = engine.query_with_filters("notes", source_type="meeting")
        assert all(r.source_type == SourceType.MEETING for r in results)

    def test_filter_by_date_range(self, engine):
        engine.store(
            "January work",
            _make_metadata(timestamp="2025-01-15T10:00:00"),
        )
        engine.store(
            "March work",
            _make_metadata(timestamp="2025-03-15T10:00:00"),
        )
        results = engine.query_with_filters(
            "work",
            date_range=("2025-03-01T00:00:00", "2025-03-31T23:59:59"),
        )
        # Only the March document should match the date filter
        for r in results:
            assert r.timestamp >= datetime.fromisoformat("2025-03-01T00:00:00")
            assert r.timestamp <= datetime.fromisoformat("2025-03-31T23:59:59")

    def test_filter_by_user(self, engine):
        engine.store(
            "Alice's commit",
            _make_metadata(related_users=["alice"]),
        )
        engine.store(
            "Bob's commit",
            _make_metadata(related_users=["bob"]),
        )
        results = engine.query_with_filters("commit", user="alice")
        assert all("alice" in r.related_users for r in results)

    def test_combined_filters(self, engine):
        engine.store(
            "Alice meeting Jan",
            _make_metadata(
                source_type="meeting",
                timestamp="2025-01-15T10:00:00",
                related_users=["alice"],
            ),
        )
        engine.store(
            "Bob commit Jan",
            _make_metadata(
                source_type="commit",
                timestamp="2025-01-15T10:00:00",
                related_users=["bob"],
            ),
        )
        results = engine.query_with_filters(
            "Jan",
            source_type="meeting",
            user="alice",
            date_range=("2025-01-01T00:00:00", "2025-01-31T23:59:59"),
        )
        for r in results:
            assert r.source_type == SourceType.MEETING
            assert "alice" in r.related_users


# ===================================================================
# 4. Result Limit of 5 in query_with_filters
# ===================================================================

class TestResultLimit:
    """query_with_filters caps results at 5."""

    def test_query_with_filters_caps_at_5(self, engine):
        for i in range(10):
            engine.store(
                f"Document number {i} about testing",
                _make_metadata(source_type="commit"),
            )
        results = engine.query_with_filters("testing", n_results=10)
        assert len(results) <= 5

    def test_query_with_filters_respects_lower_limit(self, engine):
        for i in range(10):
            engine.store(
                f"Document {i} about deployment",
                _make_metadata(source_type="commit"),
            )
        results = engine.query_with_filters("deployment", n_results=3)
        assert len(results) <= 3


# ===================================================================
# 5. Similarity Ranking
# ===================================================================

class TestSimilarityRanking:
    """Results should be sorted by descending similarity score."""

    def test_results_sorted_by_similarity_descending(self, engine):
        engine.store("Python unit testing best practices", _make_metadata())
        engine.store("Cooking recipes for dinner", _make_metadata())
        engine.store("Python pytest framework guide", _make_metadata())
        results = engine.query("Python testing", n_results=3)
        scores = [r.similarity_score for r in results]
        assert scores == sorted(scores, reverse=True)

    def test_similarity_scores_are_positive(self, engine):
        engine.store("Database migration script", _make_metadata())
        results = engine.query("Database migration", n_results=1)
        assert all(r.similarity_score > 0 for r in results)


# ===================================================================
# 6. ChromaDB Unavailability (503)
# ===================================================================

class TestChromaDBUnavailability:
    """ChromaDB errors should raise 503 HTTPException."""

    def test_init_failure_raises_503(self):
        with patch("backend.context_engine.chromadb.Client", side_effect=Exception("DB down")):
            with pytest.raises(HTTPException) as exc_info:
                ContextEngine(path=None)
            assert exc_info.value.status_code == 503
            assert "unavailable" in exc_info.value.detail.lower()

    def test_store_failure_raises_503(self, engine):
        engine.collection.add = MagicMock(side_effect=Exception("write error"))
        with pytest.raises(HTTPException) as exc_info:
            engine.store("test doc", _make_metadata())
        assert exc_info.value.status_code == 503

    def test_query_failure_raises_503(self, engine):
        engine.collection.query = MagicMock(side_effect=Exception("read error"))
        with pytest.raises(HTTPException) as exc_info:
            engine.query("test query")
        assert exc_info.value.status_code == 503


# ===================================================================
# 7. Empty Query Results
# ===================================================================

class TestEmptyResults:
    """Queries with no matches should return empty lists."""

    def test_query_empty_collection_returns_empty(self, engine):
        results = engine.query("nonexistent topic")
        assert results == []

    def test_query_with_filters_empty_collection_returns_empty(self, engine):
        results = engine.query_with_filters("nonexistent", source_type="ticket")
        assert results == []


# ===================================================================
# 8. Multiple Documents Storage and Retrieval
# ===================================================================

class TestMultipleDocuments:
    """Store multiple documents and verify retrieval."""

    def test_store_multiple_documents(self, engine):
        ids = []
        for i in range(5):
            doc_id = engine.store(
                f"Document {i}: unique content about topic {i}",
                _make_metadata(source_type="commit"),
            )
            ids.append(doc_id)
        # All IDs should be unique
        assert len(set(ids)) == 5

    def test_retrieve_specific_document_among_many(self, engine):
        engine.store("Frontend React component refactor", _make_metadata(source_type="commit"))
        engine.store("Backend database migration", _make_metadata(source_type="commit"))
        engine.store("Meeting about Q3 roadmap planning", _make_metadata(source_type="meeting"))

        results = engine.query("database migration", n_results=1)
        assert len(results) == 1
        assert "database migration" in results[0].content.lower()

    def test_multiple_source_types_stored_and_filtered(self, engine):
        engine.store("Commit: fix login bug", _make_metadata(source_type="commit"))
        engine.store("PR: add caching layer", _make_metadata(source_type="pull_request"))
        engine.store("Ticket: implement search", _make_metadata(source_type="ticket"))
        engine.store("Meeting: sprint retro", _make_metadata(source_type="meeting"))
        engine.store("Slack: deployment discussion", _make_metadata(source_type="slack"))

        commit_results = engine.query_with_filters("fix", source_type="commit")
        assert all(r.source_type == SourceType.COMMIT for r in commit_results)
