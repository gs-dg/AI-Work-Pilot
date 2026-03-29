"""Audit logging for sensitive operations."""

import json
import logging
from datetime import datetime, timezone

from backend.models.audit import AuditEntry
from backend.models.enums import AuditEventType

logger = logging.getLogger("audit")


class AuditLogger:
    """Logs auth attempts, settings changes, and credential updates."""

    def __init__(self) -> None:
        self._entries: list[AuditEntry] = []

    async def log(
        self,
        event_type: str,
        user_id: str,
        details: dict,
        ip_address: str | None = None,
    ) -> None:
        """Log an audit event with timestamp."""
        entry = AuditEntry(
            event_type=AuditEventType(event_type),
            user_id=user_id,
            timestamp=datetime.now(timezone.utc),
            details=details,
            ip_address=ip_address,
        )
        self._entries.append(entry)
        logger.info(entry.model_dump_json())

    def get_entries(self) -> list[AuditEntry]:
        """Return all stored audit entries."""
        return list(self._entries)
