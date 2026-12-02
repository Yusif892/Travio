from __future__ import annotations

import os
from typing import Any, Protocol
from uuid import UUID

from app.api.adapters import state_from_record
from app.planner.models import Itinerary
from app.services.store import trip_store


class TripRepository(Protocol):
    def load_state(self, trip_id: str) -> Any: ...

    def save_itinerary(self, trip_id: str, itinerary: Itinerary) -> None: ...


def database_configured() -> bool:
    try:
        from dotenv import load_dotenv

        load_dotenv()
    except ImportError:
        pass
    return bool(os.getenv("DATABASE_URL", "").strip())


class MemoryTripRepository:
    """Repository backed by the process-local store (no database required)."""

    def load_state(self, trip_id: str) -> Any:
        try:
            parsed = UUID(str(trip_id))
        except (ValueError, AttributeError):
            return None
        record = trip_store.get(parsed)
        return state_from_record(record) if record is not None else None

    def save_itinerary(self, trip_id: str, itinerary: Itinerary) -> None:
        parsed = UUID(str(trip_id))
        record = trip_store.get(parsed)
        if record is None:
            raise LookupError(str(trip_id))
        record.itinerary = itinerary.model_dump(mode="json")
        record.status = "awaiting_approval"
        trip_store.save(record)


def get_trip_repository() -> TripRepository:
    if database_configured():
        from app.persistence.repository import PostgresTripRepository

        return PostgresTripRepository()
    return MemoryTripRepository()


def get_trip_store() -> Any:
    if database_configured():
        from app.persistence.repository import PostgresTripStore

        return PostgresTripStore()
    return trip_store


def get_approval_store() -> Any:
    if database_configured():
        from app.persistence.repository import PostgresApprovalRepository

        return PostgresApprovalRepository()
    from app.services.approvals import approval_store

    return approval_store


def get_booking_store() -> Any:
    if database_configured():
        from app.persistence.repository import PostgresBookingRepository

        return PostgresBookingRepository()
    from app.services.bookings import booking_store

    return booking_store


def get_preference_store() -> Any:
    if database_configured():
        from app.persistence.repository import PostgresPreferenceRepository

        return PostgresPreferenceRepository()
    from app.services.preferences import preference_store

    return preference_store


def get_booking_service() -> Any:
    from app.booking.service import BookingService

    return BookingService(store=get_booking_store())


def get_verifier() -> Any:
    try:
        from app.verification.service import verify_items
    except (ImportError, AttributeError):
        return None
    return verify_items
