"""In-memory long-term preference store used when no database is configured."""
from __future__ import annotations

from uuid import UUID

from app.domain.schemas import PreferenceEntry

ANONYMOUS = "anonymous"


def _owner(user_id: str | None) -> str:
    return (user_id or "").strip() or ANONYMOUS


def _trip_key(trip_id: UUID | None) -> str | None:
    return str(trip_id) if trip_id is not None else None


class PreferenceStore:
    def __init__(self) -> None:
        self._entries: dict[tuple[str, str, str | None], PreferenceEntry] = {}

    def list(self, user_id: str | None, trip_id: UUID | None = None) -> list[PreferenceEntry]:
        owner = _owner(user_id)
        trip_key = _trip_key(trip_id)
        ordered = sorted(
            self._entries.items(),
            key=lambda item: (item[0][0], item[0][1], item[0][2] or ""),
        )
        return [
            entry
            for (entry_owner, _key, entry_trip), entry in ordered
            if entry_owner == owner and entry_trip == trip_key
        ]

    def upsert(self, user_id: str | None, entry: PreferenceEntry) -> PreferenceEntry:
        self._entries[(_owner(user_id), entry.key, _trip_key(entry.trip_id))] = entry
        return entry

    def delete(self, user_id: str | None, key: str, trip_id: UUID | None = None) -> None:
        self._entries.pop((_owner(user_id), key, _trip_key(trip_id)), None)

    def clear(self) -> None:
        self._entries.clear()


preference_store = PreferenceStore()
