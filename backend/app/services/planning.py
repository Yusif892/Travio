"""Bridge between the planning workflow and the deterministic Planner."""
from __future__ import annotations

from typing import Any

from app.domain.schemas import PreferenceEntry, TripRecord
from app.planner.llm import groq_llm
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


def planning_preferences(
    record: TripRecord,
    saved_preferences: list[PreferenceEntry] | None = None,
) -> dict[str, Any]:
    """Translate intake preferences, trip notes, and saved preferences into planner fields."""

    base = [item.strip() for item in record.trip_request.preferences if item and item.strip()]
    note_interests, pace = _extract_note_preferences(record)
    seen = {item.casefold() for item in base}
    interests = list(base)
    for topic in note_interests:
        if topic.casefold() not in seen:
            interests.append(topic)
            seen.add(topic.casefold())

    diet_tags = {"vegetarian", "vegan", "halal", "kosher", "gluten-free", "gluten_free"}
    dietary = [item for item in interests if item.casefold() in diet_tags]
    max_activities: int | None = None
    min_connection = 45
    city_speed = 20.0

    for entry in saved_preferences or []:
        key = entry.key.strip().lower()
        val = entry.value
        if key == "pace" and isinstance(val, str) and val.strip().lower() in {"relaxed", "balanced", "packed"}:
            pace = val.strip().lower()
        elif key == "max_activities_per_day":
            try:
                max_activities = int(val)
            except (TypeError, ValueError):
                pass
        elif key == "min_connection_minutes":
            try:
                min_connection = int(val)
            except (TypeError, ValueError):
                pass
        elif key == "city_travel_speed_kmh":
            try:
                city_speed = float(val)
            except (TypeError, ValueError):
                pass
        elif key == "dietary" and isinstance(val, str) and val.strip():
            for item in val.split(","):
                cleaned = item.strip()
                if cleaned and cleaned not in dietary:
                    dietary.append(cleaned)
        elif key in {"interests", "interest"} and isinstance(val, str):
            for item in val.split(","):
                cleaned = item.strip()
                if cleaned and cleaned.casefold() not in seen:
                    interests.append(cleaned)
                    seen.add(cleaned.casefold())

    return {
        "pace": pace,
        "interests": interests,
        "dietary": dietary,
        "min_connection_minutes": min_connection,
        "max_activities_per_day": max_activities,
        "city_travel_speed_kmh": city_speed,
    }


def planning_input_from_record(
    record: TripRecord,
    saved_preferences: list[PreferenceEntry] | None = None,
) -> PlanningInput:
    """Map the API trip contract onto the planner's date/currency contract."""

    request = record.trip_request
    prefs = planning_preferences(record, saved_preferences=saved_preferences)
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


def plan_trip(
    record: TripRecord,
    planner: Planner | None = None,
    saved_preferences: list[PreferenceEntry] | None = None,
) -> Itinerary | None:
    """Build and store an itinerary on the record.

    Returns ``None`` when the request does not yet have dates (clarification
    states). Planning errors are intentionally allowed to propagate so the
    workflow can record them as structured state errors.
    """

    request = record.trip_request
    if request.departure_date is None or request.return_date is None:
        return None
    active_planner = planner or Planner(llm=groq_llm())
    itinerary = active_planner.plan(
        planning_input_from_record(record, saved_preferences=saved_preferences),
        trip_id=str(record.trip_id),
    )
    record.itinerary = itinerary.model_dump(mode="json")
    return itinerary
