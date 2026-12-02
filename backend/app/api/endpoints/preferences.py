"""User preference endpoints (global defaults and per-trip overrides)."""
from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status

from app.api.deps import get_preference_store
from app.api.security import get_current_user
from app.domain.schemas import PreferenceEntry, PreferenceUpsertRequest

router = APIRouter(prefix="/preferences", tags=["preferences"])

CurrentUser = Annotated[str | None, Depends(get_current_user)]
PreferenceStore = Annotated[Any, Depends(get_preference_store)]
TripIdQuery = Annotated[UUID | None, Query()]


@router.get("", response_model=list[PreferenceEntry])
def list_preferences(
    user: CurrentUser,
    store: PreferenceStore,
    trip_id: TripIdQuery = None,
) -> list[PreferenceEntry]:
    return store.list(user, trip_id)


@router.put("", response_model=PreferenceEntry)
def upsert_preference(
    payload: PreferenceUpsertRequest,
    user: CurrentUser,
    store: PreferenceStore,
) -> PreferenceEntry:
    entry = PreferenceEntry(
        key=payload.key,
        value=payload.value,
        category=payload.category,
        trip_id=payload.trip_id,
    )
    return store.upsert(user, entry)


@router.delete("/{key}", status_code=status.HTTP_204_NO_CONTENT)
def delete_preference(
    key: str,
    user: CurrentUser,
    store: PreferenceStore,
    trip_id: TripIdQuery = None,
) -> Response:
    store.delete(user, key, trip_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
