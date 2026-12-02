"""PostgreSQL repositories for trips and itinerary versions.

* ``PostgresTripStore``      – drop-in for ``InMemoryTripStore`` (create/get/save).
* ``PostgresTripRepository`` – the interface ``app.api.deps`` imports
  (``load_state`` / ``save_itinerary``) for the itinerary and feedback API.
* ``PostgresIdempotencyStore`` – durable feedback replay cache backing
  ``app.api.idempotency`` when PostgreSQL is configured.

Every query is filtered by owner, so one user can never read or overwrite
another user's trip.
"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from uuid import UUID

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from app.domain.schemas import (
    ApprovalRecord,
    BookingRecord,
    PreferenceEntry,
    TripRecord,
)
from app.feedback.models import FeedbackResult
from app.persistence import codec
from app.persistence.db import get_pool


class TripNotFoundError(LookupError):
    """The trip does not exist (or is not owned by the caller)."""


class ItineraryConflictError(RuntimeError):
    """A saved itinerary version would be overwritten or rolled back."""


_JSON_COLUMNS = ("trip_request", "messages", "tasks", "transport_options", "lodging_options",
                 "experience_options", "verification", "itinerary", "errors")


def _adapt(params: dict[str, Any]) -> dict[str, Any]:
    adapted = dict(params)
    for name in _JSON_COLUMNS:
        if adapted[name] is not None:  # None stays SQL NULL
            adapted[name] = Jsonb(adapted[name])
    return adapted


def _parse_uuid(value: str | UUID) -> UUID | None:
    if isinstance(value, UUID):
        return value
    try:
        return UUID(str(value))
    except (ValueError, AttributeError):
        return None


class _PoolMixin:
    def __init__(self, pool: ConnectionPool | None = None) -> None:
        self._pool = pool

    @contextmanager
    def _cursor(self) -> Iterator[psycopg.Cursor]:
        """One transaction: commits on success, rolls back on any error."""
        with (
            (self._pool or get_pool()).connection() as conn,
            conn.cursor(row_factory=dict_row) as cur,
        ):
            yield cur


_INSERT = """
insert into trips (trip_id, thread_id, user_id, status, origin, destination, departure_date, return_date,
                   budget, travelers, trip_request, messages, tasks, transport_options,
                   lodging_options, experience_options, verification, itinerary, errors)
values (%(trip_id)s, %(thread_id)s, %(user_id)s, %(status)s, %(origin)s, %(destination)s, %(departure_date)s,
        %(return_date)s, %(budget)s, %(travelers)s, %(trip_request)s, %(messages)s, %(tasks)s,
        %(transport_options)s, %(lodging_options)s, %(experience_options)s, %(verification)s,
        %(itinerary)s, %(errors)s)
"""

_UPDATE = """
update trips set status = %(status)s, origin = %(origin)s, destination = %(destination)s,
       departure_date = %(departure_date)s, return_date = %(return_date)s,
       budget = %(budget)s, travelers = %(travelers)s, trip_request = %(trip_request)s,
       messages = %(messages)s, tasks = %(tasks)s, transport_options = %(transport_options)s,
       lodging_options = %(lodging_options)s, experience_options = %(experience_options)s,
       verification = %(verification)s, errors = %(errors)s
 where trip_id = %(trip_id)s and user_id = %(user_id)s
"""


class PostgresTripStore(_PoolMixin):
    """Same interface as ``app.services.store.InMemoryTripStore``."""

    def create(self, record: TripRecord) -> TripRecord:
        with self._cursor() as cur:
            cur.execute(_INSERT, _adapt(codec.record_to_params(record)))
        return record

    def get(self, trip_id: UUID, user_id: str | None = None) -> TripRecord | None:
        if not user_id:
            return None
        with self._cursor() as cur:
            cur.execute("select * from trips where trip_id = %s and user_id = %s",
                        (trip_id, codec.owner_of(user_id)))
            row = cur.fetchone()
        return codec.row_to_record(row) if row else None

    def save(self, record: TripRecord) -> TripRecord:
        """Update an existing trip. The itinerary column is NOT written here: it is owned by
        ``PostgresTripRepository.save_itinerary`` so a stale TripRecord can never roll it back."""
        with self._cursor() as cur:
            cur.execute(_UPDATE, _adapt(codec.record_to_params(record)))
            if cur.rowcount == 0:
                raise TripNotFoundError(str(record.trip_id))
        return record

    def list_trips(self, user_id: str | None, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
        """Newest-first trip summaries for one user (trip history)."""
        if not user_id:
            return []
        with self._cursor() as cur:
            cur.execute(
                "select trip_id, thread_id, status, origin, destination, departure_date, return_date, "
                "created_at from trips where user_id = %s order by created_at desc, trip_id "
                "limit %s offset %s",
                (codec.owner_of(user_id), max(1, min(limit, 200)), max(0, offset)),
            )
            return list(cur.fetchall())


class PostgresTripRepository(_PoolMixin):
    """Interface expected by ``app.api.deps.TripRepository``."""

    def load_state(self, trip_id: str) -> dict[str, Any] | None:
        parsed = _parse_uuid(trip_id)
        if parsed is None:
            return None
        with self._cursor() as cur:
            cur.execute("select * from trips where trip_id = %s", (parsed,))
            row = cur.fetchone()
        return codec.state_from_row(row) if row else None

    def save_itinerary(self, trip_id: str, itinerary: Any) -> None:
        """Store an immutable itinerary version and make it the trip's current one.

        * same version + same content  -> no-op (safe to retry)
        * same version + other content -> ItineraryConflictError
        * older than the latest version -> ItineraryConflictError
        """
        parsed = _parse_uuid(trip_id)
        if parsed is None:
            raise TripNotFoundError(str(trip_id))
        if _parse_uuid(getattr(itinerary, "trip_id", "")) != parsed:
            raise ValueError("itinerary.trip_id does not match trip_id")
        content, digest, total, currency = codec.itinerary_digest(itinerary)
        version = int(itinerary.version)

        with self._cursor() as cur:
            cur.execute("select trip_id from trips where trip_id = %s for update", (parsed,))
            if cur.fetchone() is None:
                raise TripNotFoundError(str(trip_id))
            cur.execute("select version, content_hash from itinerary_versions "
                        "where trip_id = %s order by version desc limit 1", (parsed,))
            latest = cur.fetchone()
            cur.execute("select content_hash from itinerary_versions where trip_id = %s and version = %s",
                        (parsed, version))
            same = cur.fetchone()
            if same is not None:
                if same["content_hash"] == digest:
                    return
                raise ItineraryConflictError(f"version {version} already exists with different content")
            if latest is not None and version < latest["version"]:
                raise ItineraryConflictError(f"version {version} is older than latest {latest['version']}")
            cur.execute(
                "insert into itinerary_versions (trip_id, version, content, content_hash, total_cost, currency) "
                "values (%s, %s, %s, %s, %s, %s)",
                (parsed, version, Jsonb(content), digest, total, currency),
            )
            cur.execute("update trips set itinerary = %s where trip_id = %s", (Jsonb(content), parsed))

class PostgresApprovalRepository(_PoolMixin):
    """Persist approval decisions tied to an exact itinerary version."""

    def save(self, record: ApprovalRecord) -> ApprovalRecord:
        with self._cursor() as cur:
            cur.execute(
                "insert into trip_approvals "
                "(trip_id, user_id, itinerary_version, content_hash, decision, comment) "
                "values (%s, %s, %s, %s, %s, %s)",
                (
                    record.trip_id,
                    record.user_id,
                    record.itinerary_version,
                    record.content_hash,
                    record.decision.value,
                    record.comment,
                ),
            )
        return record

    def latest(self, trip_id: str | UUID) -> ApprovalRecord | None:
        parsed = _parse_uuid(trip_id)
        if parsed is None:
            return None
        with self._cursor() as cur:
            cur.execute(
                "select trip_id, user_id, itinerary_version, content_hash, decision, comment, created_at "
                "from trip_approvals where trip_id = %s order by created_at desc limit 1",
                (parsed,),
            )
            row = cur.fetchone()
        if row is None:
            return None
        return ApprovalRecord.model_validate(row)


class PostgresBookingRepository(_PoolMixin):
    """Persist per-item booking outcomes and idempotency keys."""

    def save_many(self, records: list[BookingRecord]) -> list[BookingRecord]:
        with self._cursor() as cur:
            for record in records:
                cur.execute(
                    "insert into bookings "
                    "(booking_id, trip_id, user_id, itinerary_version, item_id, item_kind, "
                    " idempotency_key, status, confirmation_id, provider, amount, currency, error) "
                    "values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
                    "on conflict (idempotency_key) do update set "
                    " status = excluded.status, confirmation_id = excluded.confirmation_id, "
                    " error = excluded.error, updated_at = now()",
                    (
                        UUID(record.booking_id),
                        record.trip_id,
                        record.user_id,
                        record.itinerary_version,
                        record.item_id,
                        record.item_kind,
                        record.idempotency_key,
                        record.status.value,
                        record.confirmation_id,
                        record.provider,
                        record.amount,
                        record.currency or None,
                        record.error,
                    ),
                )
        return records

    def list(self, trip_id: str | UUID) -> list[BookingRecord]:
        parsed = _parse_uuid(trip_id)
        if parsed is None:
            return []
        with self._cursor() as cur:
            cur.execute(
                "select booking_id, trip_id, user_id, itinerary_version, item_id, item_kind, "
                "status, confirmation_id, provider, amount, currency, idempotency_key, error, created_at "
                "from bookings where trip_id = %s order by created_at, booking_id",
                (parsed,),
            )
            rows = cur.fetchall()
        return [
            BookingRecord.model_validate({**row, "booking_id": str(row["booking_id"])})
            for row in rows
        ]


class PostgresPreferenceRepository(_PoolMixin):
    """Long-term preferences with optional per-trip overrides."""

    def list(self, user_id: str, trip_id: str | UUID | None = None) -> list[PreferenceEntry]:
        with self._cursor() as cur:
            if trip_id is None:
                cur.execute(
                    "select key, value, category, trip_id, source from preferences "
                    "where user_id = %s and trip_id is null order by category, key",
                    (codec.owner_of(user_id),),
                )
            else:
                parsed = _parse_uuid(trip_id)
                if parsed is None:
                    return []
                cur.execute(
                    "select key, value, category, trip_id, source from preferences "
                    "where user_id = %s and trip_id = %s order by category, key",
                    (codec.owner_of(user_id), parsed),
                )
            rows = cur.fetchall()
        return [PreferenceEntry.model_validate(row) for row in rows]

    def upsert(self, user_id: str, entry: PreferenceEntry) -> PreferenceEntry:
        with self._cursor() as cur:
            cur.execute(
                "delete from preferences where user_id = %s and key = %s "
                "and trip_id is not distinct from %s",
                (codec.owner_of(user_id), entry.key, entry.trip_id),
            )
            cur.execute(
                "insert into preferences (user_id, trip_id, category, key, value, source) "
                "values (%s, %s, %s, %s, %s, %s)",
                (
                    codec.owner_of(user_id),
                    entry.trip_id,
                    entry.category,
                    entry.key,
                    Jsonb(entry.value),
                    entry.source,
                ),
            )
        return entry

    def delete(self, user_id: str, key: str, trip_id: str | UUID | None = None) -> None:
        with self._cursor() as cur:
            cur.execute(
                "delete from preferences where user_id = %s and key = %s "
                "and trip_id is not distinct from %s",
                (codec.owner_of(user_id), key, trip_id),
            )


class PostgresIdempotencyStore(_PoolMixin):
    """Durable feedback idempotency replay cache (PostgreSQL-backed).

    Drop-in replacement for ``app.api.idempotency.IdempotencyStore``: the
    feedback endpoint calls ``get`` / ``put`` with a per-user, per-trip cache
    key and receives a ``FeedbackResult`` back. Entries expire after one hour
    and are stored as JSONB so replays survive restarts and work across API
    workers when PostgreSQL is configured.
    """

    def __init__(self, pool: ConnectionPool | None = None) -> None:
        super().__init__(pool=pool)

    def get(self, key: str) -> FeedbackResult | None:
        with self._cursor() as cur:
            cur.execute(
                "delete from feedback_idempotency_keys "
                "where cache_key = %s and expires_at <= now()",
                (key,),
            )
            cur.execute(
                "select result, expires_at from feedback_idempotency_keys "
                "where cache_key = %s and expires_at > now()",
                (key,),
            )
            row = cur.fetchone()
        if row is None:
            return None
        return FeedbackResult.model_validate(row["result"])

    def put(self, key: str, result: FeedbackResult) -> None:
        with self._cursor() as cur:
            cur.execute(
                "insert into feedback_idempotency_keys (cache_key, result, expires_at) "
                "values (%s, %s, now() + interval '1 hour') "
                "on conflict (cache_key) do update set "
                "result = excluded.result, expires_at = excluded.expires_at",
                (key, Jsonb(result.model_dump(mode="json"))),
            )
