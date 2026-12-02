"""Extract trip-level request updates from natural-language refinement feedback."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from app.domain.schemas import TripRequest

DESTINATION_PATTERNS = (
    re.compile(
        r"\b(?:change|switch|update|move)?\s*(?:the\s+)?destination\s+(?:to|from\s+\w+\s+to)\s+([A-Za-z][A-Za-z\s-]{1,40}?)(?:\s+(?:instead|please|and|with|for|from)\b|[.,;!?]|$)",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:go|travel|fly)\s+to\s+([A-Za-z][A-Za-z\s-]{1,40}?)\s+instead\b",
        re.IGNORECASE,
    ),
)

ORIGIN_PATTERN = re.compile(
    r"\b(?:change\s+origin\s+to|depart\s+from|fly\s+from|origin\s*[:=]\s*)\s*([A-Za-z][A-Za-z\s-]{1,40}?)(?:\s+(?:instead|please|and|to)\b|[.,;!?]|$)",
    re.IGNORECASE,
)

DATE_RANGE_PATTERN = re.compile(
    r"\b(\d{4}-\d{2}-\d{2})\s*(?:to|until|through|-)\s*(\d{4}-\d{2}-\d{2})\b",
    re.IGNORECASE,
)
SINGLE_DATE_PATTERN = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")

DURATION_SET_PATTERN = re.compile(
    r"\b(?:make\s+it|duration\s*(?:of|to)?|for|trip\s+of)\s+(\d{1,2})\s*(?:-|\s)?days?\b|\b(\d{1,2})-day\s+trip\b",
    re.IGNORECASE,
)
DURATION_EXTEND_PATTERN = re.compile(
    r"\b(?:extend|add)\s+(?:the\s+trip\s+)?(?:by\s+)?(\d{1,2})\s+days?\b",
    re.IGNORECASE,
)
DURATION_SHORTEN_PATTERN = re.compile(
    r"\b(?:shorten|reduce|cut)\s+(?:the\s+trip\s+)?(?:by\s+)?(\d{1,2})\s+days?\b",
    re.IGNORECASE,
)

BUDGET_PATTERN = re.compile(
    r"\b(?:set|change|update|increase|raise|lower|reduce)?\s*(?:the\s+)?budget\s*(?:to|at|of|:|=)?\s*\$?\s*(\d+(?:\.\d{1,2})?)\b",
    re.IGNORECASE,
)

TRAVELERS_PATTERN = re.compile(
    r"\b(\d{1,2})\s+(?:travelers?|travellers?|people|persons?|guests?|adults?)\b",
    re.IGNORECASE,
)

PREFERENCES_PATTERN = re.compile(
    r"\b(?:prefer|focus\s+on|interests?\s*[:=]|preferences?\s*[:=]|more\s+interested\s+in)\s+([A-Za-z0-9,\s&-]{2,120}?)(?:[.;!?]|$)",
    re.IGNORECASE,
)


@dataclass(slots=True)
class TripPatchResult:
    updated_request: TripRequest
    changes: list[str] = field(default_factory=list)

    @property
    def has_changes(self) -> bool:
        return bool(self.changes)


def extract_trip_patch(message: str, current: TripRequest) -> TripPatchResult:
    """Parse destination, origin, dates, duration, budget, travelers, and preferences."""
    text = (message or "").strip()
    if not text:
        return TripPatchResult(updated_request=current)

    updates: dict[str, object] = {}
    changes: list[str] = []

    for pattern in DESTINATION_PATTERNS:
        match = pattern.search(text)
        if match:
            dest = " ".join(match.group(1).strip().split()).title()
            if dest and dest.lower() != (current.destination or "").lower():
                updates["destination"] = dest
                changes.append(f"destination → {dest}")
            break

    origin_match = ORIGIN_PATTERN.search(text)
    if origin_match:
        origin = " ".join(origin_match.group(1).strip().split()).title()
        if origin and origin.lower() != (current.origin or "").lower():
            updates["origin"] = origin
            changes.append(f"origin → {origin}")

    range_match = DATE_RANGE_PATTERN.search(text)
    if range_match:
        try:
            dep = date.fromisoformat(range_match.group(1))
            ret = date.fromisoformat(range_match.group(2))
            if ret >= dep:
                updates["departure_date"] = dep
                updates["return_date"] = ret
                changes.append(f"dates → {dep.isoformat()} to {ret.isoformat()}")
        except ValueError:
            pass
    elif current.departure_date and current.return_date:
        dep = current.departure_date
        ret = current.return_date
        dur_match = DURATION_SET_PATTERN.search(text)
        ext_match = DURATION_EXTEND_PATTERN.search(text)
        short_match = DURATION_SHORTEN_PATTERN.search(text)
        if dur_match:
            days = int(dur_match.group(1) or dur_match.group(2))
            if 1 <= days <= 30:
                new_ret = dep + timedelta(days=days - 1)
                if new_ret != ret:
                    updates["return_date"] = new_ret
                    changes.append(f"duration → {days} day(s) (until {new_ret.isoformat()})")
        elif ext_match:
            delta = int(ext_match.group(1))
            if 1 <= delta <= 30:
                new_ret = ret + timedelta(days=delta)
                updates["return_date"] = new_ret
                changes.append(f"extended trip by {delta} day(s) (until {new_ret.isoformat()})")
        elif short_match:
            delta = int(short_match.group(1))
            new_ret = ret - timedelta(days=delta)
            if new_ret >= dep:
                updates["return_date"] = new_ret
                changes.append(f"shortened trip by {delta} day(s) (until {new_ret.isoformat()})")
        else:
            single_dates = SINGLE_DATE_PATTERN.findall(text)
            if len(single_dates) == 1:
                try:
                    parsed = date.fromisoformat(single_dates[0])
                    if "return" in text.lower() and parsed >= dep:
                        updates["return_date"] = parsed
                        changes.append(f"return date → {parsed.isoformat()}")
                    elif "depart" in text.lower() or "start" in text.lower():
                        span = max((ret - dep).days, 1)
                        updates["departure_date"] = parsed
                        updates["return_date"] = parsed + timedelta(days=span)
                        changes.append(f"departure → {parsed.isoformat()}")
                except ValueError:
                    pass

    budget_match = BUDGET_PATTERN.search(text)
    if budget_match:
        try:
            new_budget = Decimal(budget_match.group(1))
            if new_budget > 0 and new_budget != current.budget:
                updates["budget"] = new_budget
                changes.append(f"budget → {new_budget} {current.currency}")
        except InvalidOperation:
            pass

    trav_match = TRAVELERS_PATTERN.search(text)
    if trav_match:
        count = int(trav_match.group(1))
        if 1 <= count <= 20 and count != current.travelers:
            updates["travelers"] = count
            changes.append(f"travelers → {count}")

    pref_match = PREFERENCES_PATTERN.search(text)
    if pref_match:
        raw_prefs = re.split(r",|\band\b", pref_match.group(1))
        prefs = [p.strip().lower() for p in raw_prefs if p.strip()]
        if prefs:
            updates["preferences"] = prefs
            changes.append(f"preferences → {', '.join(prefs)}")

    if not updates:
        return TripPatchResult(updated_request=current)

    merged = current.model_copy(update=updates)
    return TripPatchResult(updated_request=merged, changes=changes)
