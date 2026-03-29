"""Context Engine backed by embedded ChromaDB for vector storage and retrieval."""

from datetime import datetime
from uuid import uuid4

import chromadb
from fastapi import HTTPException

from backend.models.context import ContextDoc


class ContextEngine:
    """Vector storage and semantic retrieval of work context using ChromaDB."""

    def __init__(self, path: str | None = None):
        """Initialize with embedded ChromaDB.

        Args:
            path: Directory for persistent storage. If None, uses in-memory client.
        """
        try:
            if path:
                self.client = chromadb.PersistentClient(path=path)
            else:
                self.client = chromadb.Client()
            self.collection = self.client.get_or_create_collection(
                name="work_context"
            )
        except Exception:
            raise HTTPException(
                status_code=503,
                detail="Context retrieval temporarily unavailable",
            )

    def store(self, doc: str, metadata: dict) -> str:
        """Store a document with metadata in ChromaDB.

        Args:
            doc: The document text to store.
            metadata: Dict with source_type, timestamp, related_users, related_tickets.

        Returns:
            The generated document ID.
        """
        doc_id = str(uuid4())
        flat_meta = self._flatten_metadata(metadata)
        try:
            self.collection.add(
                documents=[doc],
                metadatas=[flat_meta],
                ids=[doc_id],
            )
        except Exception:
            raise HTTPException(
                status_code=503,
                detail="Context retrieval temporarily unavailable",
            )
        return doc_id

    def query(self, query: str, n_results: int = 5, filters: dict | None = None) -> list[ContextDoc]:
        """Retrieve top-k relevant documents by semantic similarity.

        Args:
            query: The search query text.
            n_results: Maximum number of results to return.
            filters: Optional dict with source_type, date_range, and/or user keys.

        Returns:
            List of ContextDoc ordered by descending similarity score.
        """
        # Extract user filter for post-filtering (ChromaDB can't substring-match metadata)
        user_filter = filters.pop("user", None) if filters else None
        try:
            where = self._build_where(filters) if filters else None
            # Fetch extra results when user filtering to ensure enough after post-filter
            fetch_count = n_results * 3 if user_filter else n_results
            results = self.collection.query(
                query_texts=[query],
                n_results=fetch_count,
                where=where,
            )
        except Exception:
            raise HTTPException(
                status_code=503,
                detail="Context retrieval temporarily unavailable",
            )
        docs = self._parse_results(results)
        if user_filter:
            docs = [d for d in docs if user_filter in d.related_users]
        return docs[:n_results]

    def query_with_filters(
        self,
        query: str,
        source_type: str | None = None,
        date_range: tuple | None = None,
        user: str | None = None,
        n_results: int = 5,
    ) -> list[ContextDoc]:
        """Filtered retrieval by source_type, date_range, and user.

        Args:
            query: The search query text.
            source_type: Filter by SourceType value (e.g. "commit", "meeting").
            date_range: Tuple of (start_iso, end_iso) ISO datetime strings.
            user: Filter by related user.
            n_results: Max results (capped at 5).

        Returns:
            List of ContextDoc matching all filters, ordered by similarity.
        """
        filters = {}
        if source_type:
            filters["source_type"] = source_type
        if date_range:
            filters["date_range"] = date_range
        if user:
            filters["user"] = user
        return self.query(query, n_results=min(n_results, 5), filters=filters)

    def _flatten_metadata(self, metadata: dict) -> dict:
        """Convert metadata to flat string values for ChromaDB storage.

        ChromaDB metadata must be flat (str, int, float, bool).
        Lists are stored as comma-separated strings.
        Timestamps are stored as both ISO string and epoch float for filtering.
        """
        related_users = metadata.get("related_users", [])
        related_tickets = metadata.get("related_tickets", [])
        timestamp_str = metadata.get("timestamp", "")
        # Store epoch float for numeric comparison in ChromaDB filters
        timestamp_epoch = 0.0
        if timestamp_str:
            try:
                from datetime import datetime
                dt = datetime.fromisoformat(timestamp_str)
                timestamp_epoch = dt.timestamp()
            except (ValueError, TypeError):
                pass
        return {
            "source_type": metadata.get("source_type", ""),
            "timestamp": timestamp_str,
            "timestamp_epoch": timestamp_epoch,
            "related_users": (
                ",".join(related_users)
                if isinstance(related_users, list)
                else related_users or ""
            ),
            "related_tickets": (
                ",".join(related_tickets)
                if isinstance(related_tickets, list)
                else related_tickets or ""
            ),
        }

    def _build_where(self, filters: dict) -> dict | None:
        """Build a ChromaDB where clause from a filter dictionary.

        Note: user filtering is handled via post-filtering in query() since
        ChromaDB cannot substring-match comma-separated metadata strings.
        """
        conditions = []
        if "source_type" in filters:
            conditions.append({"source_type": {"$eq": filters["source_type"]}})
        if "date_range" in filters:
            start, end = filters["date_range"]
            # Convert ISO strings to epoch floats for numeric comparison
            try:
                start_epoch = datetime.fromisoformat(start).timestamp()
                end_epoch = datetime.fromisoformat(end).timestamp()
                conditions.append({"timestamp_epoch": {"$gte": start_epoch}})
                conditions.append({"timestamp_epoch": {"$lte": end_epoch}})
            except (ValueError, TypeError):
                pass
        if not conditions:
            return None
        if len(conditions) == 1:
            return conditions[0]
        return {"$and": conditions}

    def _parse_results(self, results: dict) -> list[ContextDoc]:
        """Convert ChromaDB query results to a sorted list of ContextDoc."""
        docs = []
        if not results or not results.get("ids") or not results["ids"][0]:
            return docs
        for i, doc_id in enumerate(results["ids"][0]):
            meta = results["metadatas"][0][i] if results.get("metadatas") else {}
            distance = results["distances"][0][i] if results.get("distances") else 0.0
            # Convert L2 distance to similarity score
            similarity = 1.0 / (1.0 + distance)
            related_users = meta.get("related_users", "")
            related_tickets = meta.get("related_tickets", "")
            docs.append(
                ContextDoc(
                    id=doc_id,
                    content=results["documents"][0][i],
                    source_type=meta.get("source_type", "commit"),
                    timestamp=meta.get("timestamp", datetime.now().isoformat()),
                    related_users=related_users.split(",") if related_users else [],
                    related_tickets=related_tickets.split(",") if related_tickets else [],
                    similarity_score=similarity,
                )
            )
        # Sort by similarity descending
        docs.sort(key=lambda d: d.similarity_score, reverse=True)
        return docs
