"""Approval-gated, idempotent booking orchestration."""
from __future__ import annotations

from decimal import Decimal
from uuid import UUID, uuid4

from app.booking.adapters import BookingError, MockBookingAdapter
from app.domain.enums import ApprovalDecision, BookingStatus
from app.domain.schemas import ApprovalRecord, BookingRecord, BookingResponse
from app.planner.models import ItemKind, Itinerary
from app.services.bookings import BookingStore, booking_store


class BookingNotApprovedError(RuntimeError):
    pass


def _bookable_items(itinerary: Itinerary) -> list:
    items = []
    seen: set[str] = set()
    for day in itinerary.days:
        for item in day.items:
            if item.item_id in seen:
                continue
            if item.amount <= Decimal("0.00"):
                continue
            if item.kind not in (ItemKind.TRANSPORT, ItemKind.LODGING, ItemKind.ACTIVITY):
                continue
            seen.add(item.item_id)
            items.append(item)
    return items


class BookingService:
    def __init__(
        self,
        adapter: MockBookingAdapter | None = None,
        store: BookingStore | None = None,
    ) -> None:
        self._adapter = adapter or MockBookingAdapter()
        self._store = store or booking_store

    def book(
        self,
        *,
        trip_id: UUID,
        user_id: str,
        itinerary: Itinerary,
        approval: ApprovalRecord | None,
    ) -> BookingResponse:
        if approval is None:
            raise BookingNotApprovedError("No approval exists for this trip.")
        if approval.decision is not ApprovalDecision.APPROVED:
            raise BookingNotApprovedError("The current itinerary was rejected.")
        if approval.itinerary_version != itinerary.version:
            raise BookingNotApprovedError(
                "The approval does not match the current itinerary version."
            )

        existing = {record.idempotency_key: record for record in self._store.list(trip_id)}
        records: list[BookingRecord] = []
        for item in _bookable_items(itinerary):
            key = f"{trip_id}:{itinerary.version}:{item.item_id}"
            previous = existing.get(key)
            if previous is not None and previous.status is BookingStatus.CONFIRMED:
                records.append(previous)
                continue
            try:
                result = self._adapter.book(item=item, idempotency_key=key)
            except BookingError as exc:
                records.append(
                    BookingRecord(
                        booking_id=str(uuid4()),
                        trip_id=trip_id,
                        user_id=user_id,
                        itinerary_version=itinerary.version,
                        item_id=item.item_id,
                        item_kind=item.kind.value,
                        status=BookingStatus.FAILED,
                        idempotency_key=key,
                        amount=item.amount,
                        currency=item.currency,
                        error=str(exc),
                    )
                )
                continue
            records.append(
                BookingRecord(
                    booking_id=str(uuid4()),
                    trip_id=trip_id,
                    user_id=user_id,
                    itinerary_version=itinerary.version,
                    item_id=item.item_id,
                    item_kind=item.kind.value,
                    status=BookingStatus.CONFIRMED,
                    confirmation_id=result.get("confirmation_id"),
                    provider=result.get("provider", "mock"),
                    amount=item.amount,
                    currency=item.currency,
                    idempotency_key=key,
                )
            )

        self._store.save_many(records)
        confirmed = sum(1 for record in records if record.status is BookingStatus.CONFIRMED)
        failed = len(records) - confirmed
        if failed == 0:
            status = BookingStatus.CONFIRMED
        elif confirmed == 0:
            status = BookingStatus.FAILED
        else:
            status = BookingStatus.PARTIALLY_BOOKED
        return BookingResponse(
            trip_id=trip_id,
            itinerary_version=itinerary.version,
            status=status,
            partial=0 < confirmed < len(records),
            bookings=records,
        )
