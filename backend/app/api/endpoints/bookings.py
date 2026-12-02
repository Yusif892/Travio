"""Approval and booking endpoints.

An itinerary must be approved at its exact current version before any booking
is attempted. Booking itself is idempotent per trip/version/item.
"""
from __future__ import annotations

import hashlib
import json
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import (
    get_approval_store,
    get_booking_service,
    get_booking_store,
    get_trip_store,
)
from app.api.security import enforce_owner, get_current_user
from app.domain.enums import ApprovalDecision
from app.domain.schemas import (
    ApprovalRecord,
    ApprovalRequest,
    BookingRecord,
    BookingResponse,
)
from app.planner.models import Itinerary

router = APIRouter(prefix="/trips", tags=["bookings"])

CurrentUser = Annotated[str | None, Depends(get_current_user)]
TripStore = Annotated[Any, Depends(get_trip_store)]
ApprovalStore = Annotated[Any, Depends(get_approval_store)]
BookingStore = Annotated[Any, Depends(get_booking_store)]
BookingServiceDep = Annotated[Any, Depends(get_booking_service)]


def _itinerary_or_404(record: Any) -> Itinerary:
    if not record.itinerary:
        raise HTTPException(status_code=404, detail="Itinerary not ready")
    try:
        return Itinerary.model_validate(record.itinerary)
    except Exception as exc:  # stored content may predate a model change
        raise HTTPException(status_code=409, detail=f"Stored itinerary is invalid: {exc}") from exc


def _content_hash(itinerary: Itinerary) -> str:
    payload = json.dumps(
        itinerary.model_dump(mode="json"), sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@router.post("/{trip_id}/approval", response_model=ApprovalRecord)
def approve_trip(
    trip_id: UUID,
    payload: ApprovalRequest,
    user: CurrentUser,
    store: TripStore,
    approvals: ApprovalStore,
) -> ApprovalRecord:
    record = store.get(trip_id, user)
    if record is None:
        raise HTTPException(status_code=404, detail="Trip not found")
    enforce_owner(record, user)
    itinerary = _itinerary_or_404(record)
    if payload.expected_version is not None and payload.expected_version != itinerary.version:
        raise HTTPException(
            status_code=409,
            detail="Itinerary changed; refresh and approve the current version.",
        )
    approval = ApprovalRecord(
        trip_id=trip_id,
        user_id=user or "anonymous",
        itinerary_version=itinerary.version,
        content_hash=_content_hash(itinerary),
        decision=payload.decision,
        comment=payload.comment,
    )
    approvals.save(approval)
    record.approval = approval.model_dump(mode="json")
    record.status = (
        "approved" if approval.decision is ApprovalDecision.APPROVED else "rejected"
    )
    store.save(record)
    return approval


@router.post("/{trip_id}/bookings", response_model=BookingResponse)
def create_bookings(
    trip_id: UUID,
    user: CurrentUser,
    store: TripStore,
    approvals: ApprovalStore,
    service: BookingServiceDep,
) -> BookingResponse:
    record = store.get(trip_id, user)
    if record is None:
        raise HTTPException(status_code=404, detail="Trip not found")
    enforce_owner(record, user)
    itinerary = _itinerary_or_404(record)
    approval = approvals.latest(trip_id)
    if approval is None and record.approval:
        approval = ApprovalRecord.model_validate(record.approval)
    try:
        result = service.book(
            trip_id=trip_id,
            user_id=user or "anonymous",
            itinerary=itinerary,
            approval=approval,
        )
    except Exception as exc:  # BookingNotApprovedError and provider errors
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    record.bookings = [booking.model_dump(mode="json") for booking in result.bookings]
    record.status = "booked" if not result.partial else "partially_booked"
    if result.status.value == "failed":
        record.status = "failed"
    store.save(record)
    return result


@router.get("/{trip_id}/bookings", response_model=list[BookingRecord])
def list_bookings(
    trip_id: UUID,
    user: CurrentUser,
    store: TripStore,
    bookings: BookingStore,
) -> list[BookingRecord]:
    record = store.get(trip_id, user)
    if record is None:
        raise HTTPException(status_code=404, detail="Trip not found")
    enforce_owner(record, user)
    return bookings.list(trip_id)
