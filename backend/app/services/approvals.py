"""In-memory approval store used when no database is configured."""
from __future__ import annotations

from uuid import UUID

from app.domain.schemas import ApprovalRecord


def _key(trip_id: str | UUID) -> UUID | None:
    try:
        return trip_id if isinstance(trip_id, UUID) else UUID(str(trip_id))
    except (ValueError, AttributeError):
        return None


class ApprovalStore:
    def __init__(self) -> None:
        self._records: dict[UUID, ApprovalRecord] = {}

    def save(self, record: ApprovalRecord) -> ApprovalRecord:
        self._records[record.trip_id] = record
        return record

    def latest(self, trip_id: str | UUID) -> ApprovalRecord | None:
        key = _key(trip_id)
        return self._records.get(key) if key is not None else None

    def clear(self) -> None:
        self._records.clear()


approval_store = ApprovalStore()
