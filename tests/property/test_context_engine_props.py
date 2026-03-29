"""Property-based tests for the Context Engine (ChromaDB vector storage and retrieval).

Covers:
- Property 1: Round-trip (store then query returns original content)
- Property 17: Metadata preservation (all metadata fields survive store/retrieve)
- Property 18: Ranking/limit (results sorted by descending similarity, count <= n_results)
- Property 19: Filter compliance (all returned results satisfy active filters)
"""

from datetime import datetime

import pytest
from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st

from backend.context_engine import ContextEngine
from backend.models.enums import SourceType


# ---------------------------------------------------------------------------
# Shared engine — reuse one ChromaDB client, reset collection per test call
# ---------------------------------------------------------------------------

_shared_engine = None


def _get_engine() -> ContextEngine:
    """Reuse a single in-memory ChromaDB client, wiping the collection each call."""
    global _shared_engine
    if _shared_engine is None:
        _shared_engine = ContextEngine(path=None)
    _shared_engine.client.delete_collection("work_context")
    _shared_engine.collection = _shared_engine.client.get_or_create_collection(
        name="work_context"
    )
    return _shared_engine


# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

source_type_values = st.sampled_from([e.value for e in SourceType])

timestamps = st.datetimes(
    min_value=datetime(2023, 1, 1),
    max_value=datetime(2025, 12, 31),
).map(lambda dt: dt.replace(microsecond=0).isoformat())

user_names = st.text(
    alphabet=st.characters(whitelist_categories=("Ll",), whitelist_characters="_"),
    min_size=2, max_size=8,
).filter(lambda s: s.strip() != "" and "," not in s)

ticket_ids = st.from_regex(r"WORK-[0-9]{1,3}", fullmatch=True)

doc_content = st.text(
    alphabet=st.characters(whitelist_categories=("L", "N", "Z"), whitelist_characters=" .-"),
    min_size=10, max_size=80,
).filter(lambda s: len(s.strip()) >= 10)

metadata_strategy = st.fixed_dictionaries({
    "source_type": source_type_values,
    "timestamp": timestamps,
    "related_users": st.lists(user_names, min_size=0, max_size=2),
    "related_tickets": st.lists(ticket_ids, min_size=0, max_size=2),
})

_PBT_SETTINGS = settings(max_examples=10, suppress_health_check=[HealthCheck.too_slow], deadline=None)


# ===================================================================
# Property 1: Context Engine storage round-trip
# ===================================================================

class TestRoundTripProperty:
    """Store then query returns original content."""

    @given(content=doc_content, meta=metadata_strategy)
    @_PBT_SETTINGS
    def test_stored_document_is_retrievable(self, content, meta):
        """**Validates: Requirements 1.4, 2.5, 9.1**"""
        engine = _get_engine()
        doc_id = engine.store(content, meta)
        assert isinstance(doc_id, str) and len(doc_id) > 0
        results = engine.query(content, n_results=5)
        assert content in [r.content for r in results]


# ===================================================================
# Property 17: Context Engine metadata preservation
# ===================================================================

class TestMetadataPreservationProperty:
    """All metadata fields survive store/retrieve."""

    @given(content=doc_content, meta=metadata_strategy)
    @_PBT_SETTINGS
    def test_metadata_survives_round_trip(self, content, meta):
        """**Validates: Requirements 9.2**"""
        engine = _get_engine()
        engine.store(content, meta)
        results = engine.query(content, n_results=5)
        matching = [r for r in results if r.content == content]
        assert len(matching) >= 1
        doc = matching[0]
        assert doc.source_type.value == meta["source_type"]
        assert doc.timestamp == datetime.fromisoformat(meta["timestamp"])
        assert sorted(doc.related_users) == sorted(meta["related_users"])
        assert sorted(doc.related_tickets) == sorted(meta["related_tickets"])


# ===================================================================
# Property 18: Ranking and limit
# ===================================================================

class TestRankingAndLimitProperty:
    """Results ordered by decreasing similarity, count <= n_results."""

    @given(
        docs=st.lists(st.tuples(doc_content, metadata_strategy), min_size=1, max_size=4),
        query_text=doc_content,
        n_results=st.integers(min_value=1, max_value=5),
    )
    @_PBT_SETTINGS
    def test_results_sorted_and_capped(self, docs, query_text, n_results):
        """**Validates: Requirements 9.3**"""
        engine = _get_engine()
        for c, m in docs:
            engine.store(c, m)
        results = engine.query(query_text, n_results=n_results)
        assert len(results) <= n_results
        scores = [r.similarity_score for r in results]
        assert scores == sorted(scores, reverse=True)

    @given(
        docs=st.lists(st.tuples(doc_content, metadata_strategy), min_size=6, max_size=8),
        query_text=doc_content,
    )
    @_PBT_SETTINGS
    def test_query_with_filters_caps_at_5(self, docs, query_text):
        """**Validates: Requirements 9.3**"""
        engine = _get_engine()
        for c, m in docs:
            engine.store(c, m)
        results = engine.query_with_filters(query_text, n_results=10)
        assert len(results) <= 5


# ===================================================================
# Property 19: Filter compliance
# ===================================================================

class TestFilterComplianceProperty:
    """Returned results satisfy active filters."""

    @given(
        docs=st.lists(st.tuples(doc_content, metadata_strategy), min_size=2, max_size=4),
        filter_source=source_type_values,
    )
    @_PBT_SETTINGS
    def test_source_type_filter(self, docs, filter_source):
        """**Validates: Requirements 9.4**"""
        engine = _get_engine()
        for c, m in docs:
            engine.store(c, m)
        results = engine.query_with_filters("work", source_type=filter_source)
        for r in results:
            assert r.source_type.value == filter_source

    @given(docs=st.lists(st.tuples(doc_content, metadata_strategy), min_size=2, max_size=4))
    @_PBT_SETTINGS
    def test_date_range_filter(self, docs):
        """**Validates: Requirements 9.4**"""
        engine = _get_engine()
        for c, m in docs:
            engine.store(c, m)
        start_iso = "2024-06-01T00:00:00"
        end_iso = "2024-12-31T23:59:59"
        start_dt = datetime.fromisoformat(start_iso)
        end_dt = datetime.fromisoformat(end_iso)
        results = engine.query_with_filters("work", date_range=(start_iso, end_iso))
        for r in results:
            assert start_dt <= r.timestamp <= end_dt

    @given(
        target_user=user_names,
        docs=st.lists(st.tuples(doc_content, metadata_strategy), min_size=1, max_size=3),
    )
    @_PBT_SETTINGS
    def test_user_filter(self, target_user, docs):
        """**Validates: Requirements 9.4**"""
        engine = _get_engine()
        for c, m in docs:
            engine.store(c, m)
        engine.store("guaranteed user doc", {
            "source_type": "commit", "timestamp": "2024-06-15T12:00:00",
            "related_users": [target_user], "related_tickets": [],
        })
        results = engine.query_with_filters("work", user=target_user)
        for r in results:
            assert target_user in r.related_users
