from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from app.domain.schemas import TripRecord
from app.planner.planning_input import PlanningInput
from app.planner.utils import get_value


def state_from_record(record: TripRecord) -> dict[str, Any]:
    """Expose an in-memory TripRecord through the repository state contract."""

    request = record.trip_request
    return {
        "trip_id": str(record.trip_id),
        "owner_id": record.user_id,
        "user_id": record.user_id,
        "status": record.status,
        "trip_request": {
            **request.model_dump(mode="json"),
            "trip_id": str(record.trip_id),
            "start_date": request.departure_date,
            "end_date": request.return_date,
            "currency": request.currency,
            "pace": "balanced",
        },
        "messages": list(record.messages),
        "transport_options": list(record.transport_options),
        "lodging_options": list(record.lodging_options),
        "experience_options": list(record.experience_options),
        "verification": record.verification,
        "itinerary": record.itinerary,
        "preferences": {
            "pace": "balanced",
            "interests": list(request.preferences),
            "min_connection_minutes": 45,
            "max_activities_per_day": None,
            "city_travel_speed_kmh": 20.0,
        },
        "errors": [error.model_dump() for error in record.errors],
    }


def _options(state: Any, name: str) -> tuple[Any, ...]:
    value = get_value(state, name, None) or ()
    if isinstance(value, Iterable) and not isinstance(value, (str, bytes, dict)):
        return tuple(value)
    return ()


def planning_input_from_state(state: Any) -> PlanningInput:
    trip = get_value(state, "trip_request", None)
    if trip is None:
        raise ValueError("Trip state has no trip_request")
    return PlanningInput(
        trip=trip,
        transport=_options(state, "transport_options"),
        lodging=_options(state, "lodging_options"),
        experiences=_options(state, "experience_options"),
        preferences=get_value(state, "preferences", None),
        selected_transport_ids=tuple(get_value(state, "selected_transport_ids", ()) or ()),
        selected_lodging_id=get_value(state, "selected_lodging_id", None),
        selected_experience_ids=tuple(get_value(state, "selected_experience_ids", ()) or ()),
        previous_plan=get_value(state, "itinerary", None),
    )
