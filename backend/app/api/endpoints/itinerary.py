from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path

from app.api.adapters import state_from_record
from app.api.deps import TripRepository, get_trip_repository
from app.api.security import enforce_owner, get_current_user
from app.planner.models import Itinerary
from app.planner.utils import get_value
from app.services.store import trip_store

router = APIRouter(tags=["itinerary"])

TripId = Annotated[
    str,
    Path(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$"),
]


def _state_from_memory(trip_id: str, user: str | None) -> dict | None:
    """Fall back to the in-memory store when no persistence adapter is wired."""

    try:
        parsed = UUID(trip_id)
    except (ValueError, AttributeError):
        return None
    record = trip_store.get(parsed, user)
    return state_from_record(record) if record is not None else None


@router.get("/trips/{trip_id}/itinerary", response_model=Itinerary)
def get_itinerary(
    trip_id: TripId,
    user: str | None = Depends(get_current_user),
    repository: TripRepository = Depends(get_trip_repository),
) -> Itinerary:
    state = repository.load_state(trip_id)
    if state is None:
        state = _state_from_memory(trip_id, user)
    if state is None:
        raise HTTPException(status_code=404, detail="Trip not found")
    enforce_owner(state, user)

    itinerary = get_value(state, "itinerary", None)
    if itinerary is None:
        raise HTTPException(status_code=404, detail="Itinerary not found")
    if isinstance(itinerary, dict):
        itinerary = Itinerary.model_validate(itinerary)
    return itinerary
