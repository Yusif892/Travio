"""Bridge between the planning workflow and the deterministic Planner."""
from __future__ import annotations

from typing import Any

from app.domain.schemas import TripRecord
from app.planner.models import Itinerary
from app.planner.planning_input import PlanningInput
from app.planner.service import Planner


def planning_preferences(record: TripRecord) -> dict[str, Any]:
    """Translate the intake preference list into planner preference fields."""

    interests = [item for item in record.trip_request.preferences if item]
    diet_tags = {"vegetarian", "vegan", "halal", "kosher", "gluten-free", "gluten_free"}
    return {
        "pace": "balanced",
        "interests": interests,
        "dietary": [item for item in interests if item.casefold() in diet_tags],
        "min_connection_minutes": 45,
        "max_activities_per_day": None,
        "city_travel_speed_kmh": 20.0,
    }


def planning_input_from_record(record: TripRecord) -> PlanningInput:
    """Map the API trip contract onto the planner's date/currency contract."""

    request = record.trip_request
    trip = {
        "trip_id": str(record.trip_id),
        "origin": request.origin,
        "destination": request.destination,
        "start_date": request.departure_date,
        "end_date": request.return_date,
        "budget": request.budget,
        "travelers": request.travelers,
        "currency": request.currency,
        "pace": "balanced",
    }
    return PlanningInput(
        trip=trip,
        transport=tuple(record.transport_options),
        lodging=tuple(record.lodging_options),
        experiences=tuple(record.experience_options),
        preferences=planning_preferences(record),
    )


def plan_trip(record: TripRecord, planner: Planner | None = None) -> Itinerary | None:
    """Build and store an itinerary on the record.

    Returns ``None`` when the request does not yet have dates (clarification
    states). Planning errors are intentionally allowed to propagate so the
    workflow can record them as structured state errors.
    """

    request = record.trip_request
    if request.departure_date is None or request.return_date is None:
        return None
    itinerary = (planner or Planner()).plan(
        planning_input_from_record(record), trip_id=str(record.trip_id)
    )
    record.itinerary = itinerary.model_dump(mode="json")
    return itinerary
