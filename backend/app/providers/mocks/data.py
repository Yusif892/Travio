"""Deterministic fixture data shared by the mock providers."""
from __future__ import annotations

from datetime import date, datetime, time
from typing import Any

CITY_COORDS: dict[str, tuple[float, float]] = {
    "rome": (41.9028, 12.4964),
    "paris": (48.8566, 2.3522),
    "london": (51.5074, -0.1278),
    "cairo": (30.0444, 31.2357),
    "barcelona": (41.3874, 2.1686),
    "dubai": (25.2048, 55.2708),
    "tokyo": (35.6762, 139.6503),
    "new york": (40.7128, -74.0060),
    "istanbul": (41.0082, 28.9784),
    "athens": (37.9838, 23.7275),
}


def city_coordinates(destination: str | None) -> tuple[float, float]:
    key = (destination or "").strip().casefold()
    if key in CITY_COORDS:
        return CITY_COORDS[key]
    # Stable pseudo-coordinates so unknown destinations still schedule sanely.
    digest = sum(ord(char) for char in key) if key else 1
    return (round((digest % 120) - 60 + 0.5, 4), round((digest % 300) - 150 + 0.5, 4))


def slug(value: str | None) -> str:
    text = "".join(char if char.isalnum() else "-" for char in (value or "trip").casefold())
    return "-".join(part for part in text.split("-") if part) or "trip"


def as_date(value: Any, fallback: date) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            return fallback
    return fallback


def trip_dates(query: dict[str, Any]) -> tuple[date, date]:
    trip = query.get("trip_request") or {}
    today = date.today()
    start = as_date(trip.get("departure_date") or trip.get("start_date"), today)
    end = as_date(trip.get("return_date") or trip.get("end_date"), start)
    return start, max(end, start)


def currency_of(query: dict[str, Any]) -> str:
    trip = query.get("trip_request") or {}
    return str(trip.get("currency") or query.get("currency") or "USD").upper()


def travelers_of(query: dict[str, Any]) -> int:
    trip = query.get("trip_request") or {}
    try:
        return max(1, int(trip.get("travelers") or 1))
    except (TypeError, ValueError):
        return 1


def origin_of(query: dict[str, Any]) -> str:
    trip = query.get("trip_request") or {}
    return str(trip.get("origin") or query.get("origin") or "Origin")


def destination_of(query: dict[str, Any]) -> str:
    trip = query.get("trip_request") or {}
    return str(trip.get("destination") or query.get("destination") or "Destination")


def at(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(day, time(hour, minute))
