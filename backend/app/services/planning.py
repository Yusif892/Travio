"""Bridge between the planning workflow and the deterministic Planner."""
from __future__ import annotations

from typing import Any

from app.domain.schemas import TripRecord
from app.planner.models import Itinerary
from app.planner.planning_input import PlanningInput
from app.planner.service import Planner


def _extract_note_preferences(record: TripRecord) -> tuple[list[str], str]:
    """Extract extra interest keywords and pace hints from user trip notes/messages."""
    text = " ".join(
        str(msg.get("content", ""))
        for msg in record.messages
        if msg.get("role") == "user"
    ).lower()
    pace = "balanced"
    if any(tok in text for tok in ("relaxed", "slow pace", "chill", "easygoing")):
        pace = "relaxed"
    elif any(tok in text for tok in ("packed", "busy", "fast pace", "as much as possible")):
        pace = "packed"

    known_topics = (
        "shopping",
        "mall",
        "boutique",
        "market",
        "museum",
        "museums",
        "art",
        "gallery",
        "history",
        "food",
        "restaurant",
        "dining",
        "park",
        "nature",
        "beach",
        "nightlife",
        "spa",
        "wellness",
        "culture",
        "architecture",
        "tour",
        "cruise",
        "family",
    )
    extra = [topic for topic in known_topics if topic in text]
    return extra, pace


def planning_preferences(record: TripRecord) -> dict[str, Any]:
    """Translate intake preferences and trip notes into planner preference fields."""

    base = [item.strip() for item in record.trip_request.preferences if item and item.strip()]
    note_interests, pace = _extract_note_preferences(record)
    seen = {item.casefold() for item in base}
    interests = list(base)
    for topic in note_interests:
        if topic.casefold() not in seen:
            interests.append(topic)
            seen.add(topic.casefold())
    diet_tags = {"vegetarian", "vegan", "halal", "kosher", "gluten-free", "gluten_free"}
    return {
        "pace": pace,
        "interests": interests,
        "dietary": [item for item in interests if item.casefold() in diet_tags],
        "min_connection_minutes": 45,
        "max_activities_per_day": None,
        "city_travel_speed_kmh": 20.0,
    }


def planning_input_from_record(record: TripRecord) -> PlanningInput:
    """Map the API trip contract onto the planner's date/currency contract."""

    request = record.trip_request
    prefs = planning_preferences(record)
    trip = {
        "trip_id": str(record.trip_id),
        "origin": request.origin,
        "destination": request.destination,
        "start_date": request.departure_date,
        "end_date": request.return_date,
        "budget": request.budget,
        "travelers": request.travelers,
        "currency": request.currency,
        "pace": prefs["pace"],
    }
    return PlanningInput(
        trip=trip,
        transport=tuple(record.transport_options),
        lodging=tuple(record.lodging_options),
        experiences=tuple(record.experience_options),
        preferences=prefs,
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
