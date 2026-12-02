"""In-memory booking store used when no database is configured."""
from __future__ import annotations

from uuid import UUID

from app.domain.schemas import BookingRecord


def _key(trip_id: str | UUID) -> UUID | None:
    try:
        return trip_id if isinstance(trip_id, UUID) else UUID(str(trip_id))
    except (ValueError, AttributeError):
        return None


class BookingStore:
    def __init__(self) -> None:
        self._records: dict[UUID, dict[str, BookingRecord]] = {}

    def save_many(self, records: list[BookingRecord]) -> list[BookingRecord]:
        for record in records:
            self._records.setdefault(record.trip_id, {})[record.idempotency_key] = record
        return records

    def list(self, trip_id: str | UUID) -> list[BookingRecord]:
        key = _key(trip_id)
        if key is None:
            return []
        return list(self._records.get(key, {}).values())

    def clear(self) -> None:
        self._records.clear()


booking_store = BookingStore()
