"""Adapters that connect the planner's models to deterministic verification.

``verify_items`` is the small contract used by the feedback replanner: it
returns a mapping of ``item_id`` to a pass/fail outcome. ``verify_plan`` runs
the full TRV-04 check set against a planned itinerary and returns a
``VerificationResult`` that can be stored on the trip record.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime, time
from typing import Any

from app.planner.geo import travel_minutes
from app.planner.models import ItemKind, ScheduledItem
from app.planner.models import Itinerary as PlanItinerary
from app.planner.planning_input import PlanningInput
from app.planner.utils import get_value
from app.reliability.checks import Activity, verify_itinerary
from app.reliability.checks import Itinerary as CheckItinerary
from app.reliability.contracts import VerificationResult

DIET_TAGS = {"vegetarian", "vegan", "halal", "kosher", "gluten-free", "gluten_free"}


def _structural_issues(item: ScheduledItem) -> list[str]:
    issues: list[str] = []
    if item.end <= item.start:
        issues.append("item ends before it starts")
    if not (item.title or "").strip():
        issues.append("item is missing a title")
    if item.amount < 0:
        issues.append("item amount cannot be negative")
    if item.currency and (len(item.currency) != 3 or not item.currency.isalpha()):
        issues.append("item currency must be a 3-letter code")
    if item.quantity < 0:
        issues.append("item quantity cannot be negative")
    if item.location is not None:
        if not -90 <= item.location.lat <= 90:
            issues.append("item latitude is out of range")
        if not -180 <= item.location.lng <= 180:
            issues.append("item longitude is out of range")
    return issues


def verify_items(items: Iterable[ScheduledItem]) -> dict[str, dict[str, Any]]:
    """Per-item structural verification used by feedback replanning."""

    outcomes: dict[str, dict[str, Any]] = {}
    for item in items:
        issues = _structural_issues(item)
        outcomes[item.item_id] = {
            "passed": not issues,
            "reason": "; ".join(issues) if issues else None,
        }
    return outcomes


def _experience_by_id(planning: PlanningInput) -> dict[str, Any]:
    return {
        str(get_value(option, "id")): option for option in planning.experiences
    }


def _opening_windows(option: Any) -> list[tuple[time, time]]:
    raw = get_value(option, "opening_hours", None) if option is not None else None
    if not raw:
        return []
    if isinstance(raw, Mapping):
        entries = [raw]
    elif (
        isinstance(raw, (tuple, list))
        and len(raw) >= 2
        and not isinstance(raw[0], (Mapping, tuple, list))
        and not isinstance(raw[1], (Mapping, tuple, list))
    ):
        entries = [raw]
    elif isinstance(raw, (tuple, list)):
        entries = raw
    else:
        return []

    windows: list[tuple[time, time]] = []
    for entry in entries:
        if isinstance(entry, Mapping):
            opens = entry.get("opens") or entry.get("open") or entry.get("start")
            closes = entry.get("closes") or entry.get("close") or entry.get("end")
        elif isinstance(entry, (tuple, list)) and len(entry) >= 2:
            opens, closes = entry[0], entry[1]
        else:
            continue
        try:
            start = opens if isinstance(opens, time) else time.fromisoformat(str(opens))
            end = closes if isinstance(closes, time) else time.fromisoformat(str(closes))
        except (TypeError, ValueError):
            continue
        if end > start:
            windows.append((start, end))
    return windows


def _required_diet(planning: PlanningInput) -> set[str]:
    preferences = planning.preferences
    explicit = get_value(preferences, "dietary", None)
    if explicit:
        return {str(tag).casefold() for tag in explicit}
    interests = get_value(preferences, "interests", ()) or ()
    return {str(tag).casefold() for tag in interests if str(tag).casefold() in DIET_TAGS}


def to_check_itinerary(itinerary: PlanItinerary, planning: PlanningInput) -> CheckItinerary:
    experiences = _experience_by_id(planning)
    speed = float(get_value(planning.preferences, "city_travel_speed_kmh", 20.0) or 20.0)
    activities: list[Activity] = []
    for day in itinerary.days:
        previous_location = None
        for item in sorted(day.items, key=lambda entry: (entry.start, entry.end, entry.item_id)):
            option = experiences.get(item.source_id or item.item_id)
            opening_windows = _opening_windows(option)
            travel = (
                travel_minutes(previous_location, item.location, speed)
                if item.kind is ItemKind.ACTIVITY
                else 0
            )
            activities.append(
                Activity(
                    name=item.title,
                    start=item.start,
                    end=item.end,
                    opening_windows=opening_windows,
                    cost=float(item.amount),
                    is_meal=bool(get_value(option, "is_meal", False)),
                    diet_tags={str(tag).casefold() for tag in (get_value(option, "diet_tags", ()) or ())},
                    unsafe=bool(get_value(option, "unsafe", False)),
                    travel_minutes_from_prev=travel,
                )
            )
            if item.location is not None:
                previous_location = item.location
    trip = planning.trip
    start = get_value(trip, "start_date")
    end = get_value(trip, "end_date")
    budget = get_value(trip, "budget", 0)
    return CheckItinerary(
        activities=activities,
        budget=float(budget or 0),
        trip_start=datetime.combine(start, time.min),
        trip_end=datetime.combine(end, time.max),
        required_diet=_required_diet(planning),
    )


def verify_plan(itinerary: PlanItinerary, planning: PlanningInput) -> VerificationResult:
    return verify_itinerary(to_check_itinerary(itinerary, planning))


def verification_to_dict(result: VerificationResult) -> dict[str, Any]:
    return {
        "passed": result.passed,
        "issues": [
            {
                "code": issue.code,
                "message": issue.message,
                "severity": issue.severity.value,
            }
            for issue in result.issues
        ],
        "refetch_requests": [
            {"item_id": request.item_id, "tool": request.tool, "reason": request.reason}
            for request in result.refetch_requests
        ],
    }


def make_verifier(planning: PlanningInput):
    """Context-aware per-item verifier for feedback replanning."""

    experiences = _experience_by_id(planning)
    trip = planning.trip
    start = get_value(trip, "start_date")
    end = get_value(trip, "end_date")

    def verify(items: Iterable[ScheduledItem]) -> dict[str, dict[str, Any]]:
        outcomes: dict[str, dict[str, Any]] = {}
        for item in items:
            issues = _structural_issues(item)
            if item.start.date() < start or item.end.date() > end:
                issues.append("item falls outside the trip dates")
            option = experiences.get(item.source_id or item.item_id)
            opening_windows = _opening_windows(option)
            if opening_windows and not any(
                item.start.time() >= opens and item.end.time() <= closes
                for opens, closes in opening_windows
            ):
                hours = ", ".join(f"{opens}-{closes}" for opens, closes in opening_windows)
                issues.append(f"item is outside opening hours {hours}")
            outcomes[item.item_id] = {
                "passed": not issues,
                "reason": "; ".join(issues) if issues else None,
            }
        return outcomes

    return verify
