"""Normalise raw provider payloads into one schema the planner understands."""
from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, date, datetime, time
from decimal import Decimal, InvalidOperation
from typing import Any


class NormalizationError(ValueError):
    pass


def _as_datetime(value: Any, label: str) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError as exc:
            raise NormalizationError(f"{label} is not a valid datetime") from exc
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone(UTC).replace(tzinfo=None)
        return parsed
    raise NormalizationError(f"{label} must be a datetime")


def _as_date(value: Any, label: str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError as exc:
            raise NormalizationError(f"{label} is not a valid date") from exc
    raise NormalizationError(f"{label} must be a date")


def _as_time(value: Any, label: str) -> time:
    if isinstance(value, datetime):
        return value.time()
    if isinstance(value, time):
        return value
    if isinstance(value, str):
        for fmt in ("%H:%M", "%H:%M:%S"):
            try:
                return datetime.strptime(value, fmt).time()
            except ValueError:
                continue
    raise NormalizationError(f"{label} must be a time")


def _as_decimal(value: Any, label: str) -> Decimal | None:
    if value is None:
        return None
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise NormalizationError(f"{label} must be a number") from exc
    if amount < 0:
        raise NormalizationError(f"{label} cannot be negative")
    return amount.quantize(Decimal("0.01"))


def _as_float(value: Any, label: str) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise NormalizationError(f"{label} must be a number") from exc


def normalize_transport(
    raw: dict[str, Any], *, source: str, fetched_at: datetime, currency: str
) -> dict[str, Any]:
    option_id = str(raw.get("id") or "").strip()
    if not option_id:
        raise NormalizationError("transport option is missing an id")
    depart = _as_datetime(raw.get("depart_at"), f"{option_id}.depart_at")
    arrive = _as_datetime(raw.get("arrive_at"), f"{option_id}.arrive_at")
    if arrive <= depart:
        raise NormalizationError(f"{option_id}.arrive_at must be after depart_at")
    price = _as_decimal(raw.get("price"), f"{option_id}.price")
    return {
        "id": option_id,
        "mode": str(raw.get("mode") or "transport"),
        "origin": str(raw.get("origin") or ""),
        "destination": str(raw.get("destination") or ""),
        "depart_at": depart,
        "arrive_at": arrive,
        "price": price,
        "currency": str(raw.get("currency") or currency).upper(),
        "stops": int(raw.get("stops") or 0),
        "source": source,
        "fetched_at": fetched_at,
    }


def normalize_lodging(
    raw: dict[str, Any], *, source: str, fetched_at: datetime, currency: str
) -> dict[str, Any]:
    option_id = str(raw.get("id") or "").strip()
    if not option_id:
        raise NormalizationError("lodging option is missing an id")
    check_in = _as_datetime(raw.get("check_in"), f"{option_id}.check_in")
    check_out = _as_datetime(raw.get("check_out"), f"{option_id}.check_out")
    if check_out <= check_in:
        raise NormalizationError(f"{option_id}.check_out must be after check_in")
    nightly = _as_decimal(raw.get("nightly_price"), f"{option_id}.nightly_price")
    total = _as_decimal(raw.get("total_price"), f"{option_id}.total_price")
    nights = max((check_out.date() - check_in.date()).days, 1)
    if total is None and nightly is not None:
        total = (nightly * nights).quantize(Decimal("0.01"))
    if total is not None and nightly is not None:
        expected = (nightly * nights).quantize(Decimal("0.01"))
        if abs(total - expected) > Decimal("0.02"):
            raise NormalizationError(f"{option_id}.total_price does not match nightly price x nights")
    return {
        "id": option_id,
        "name": str(raw.get("name") or "Lodging"),
        "lat": _as_float(raw.get("lat"), f"{option_id}.lat"),
        "lng": _as_float(raw.get("lng"), f"{option_id}.lng"),
        "nightly_price": nightly,
        "total_price": total,
        "currency": str(raw.get("currency") or currency).upper(),
        "check_in": check_in,
        "check_out": check_out,
        "cancellation_terms": str(raw.get("cancellation_terms") or "See provider policy"),
        "source": source,
        "fetched_at": fetched_at,
    }


def _normalize_hours(raw: Any, label: str) -> list[tuple[time, time]]:
    windows: list[tuple[time, time]] = []
    if not raw:
        return windows
    if isinstance(raw, Iterable) and not isinstance(raw, (str, bytes, dict)):
        entries = list(raw)
    else:
        entries = [raw]
    for entry in entries:
        if isinstance(entry, dict):
            opens = entry.get("opens") or entry.get("open") or entry.get("start")
            closes = entry.get("closes") or entry.get("close") or entry.get("end")
        elif isinstance(entry, (tuple, list)) and len(entry) >= 2:
            opens, closes = entry[0], entry[1]
        else:
            raise NormalizationError(f"{label} has an invalid opening-hours entry")
        start = _as_time(opens, f"{label}.opens")
        end = _as_time(closes, f"{label}.closes")
        if end <= start:
            raise NormalizationError(f"{label}.closes must be after opens")
        windows.append((start, end))
    return sorted(windows)


def normalize_experience(
    raw: dict[str, Any], *, source: str, fetched_at: datetime, currency: str
) -> dict[str, Any]:
    option_id = str(raw.get("id") or "").strip()
    if not option_id:
        raise NormalizationError("experience option is missing an id")
    duration = raw.get("duration_minutes")
    duration_minutes = int(duration) if duration is not None else None
    if duration_minutes is not None and duration_minutes <= 0:
        raise NormalizationError(f"{option_id}.duration_minutes must be positive")
    return {
        "id": option_id,
        "name": str(raw.get("name") or "Activity"),
        "category": str(raw.get("category") or "activity"),
        "lat": _as_float(raw.get("lat"), f"{option_id}.lat"),
        "lng": _as_float(raw.get("lng"), f"{option_id}.lng"),
        "opening_hours": _normalize_hours(raw.get("opening_hours"), option_id),
        "duration_minutes": duration_minutes,
        "price": _as_decimal(raw.get("price"), f"{option_id}.price"),
        "currency": str(raw.get("currency") or currency).upper(),
        "indoor": bool(raw.get("indoor", False)),
        "is_meal": bool(raw.get("is_meal", False)),
        "diet_tags": list(raw.get("diet_tags") or []),
        "source": source,
        "fetched_at": fetched_at,
    }


def normalize_many(items: Iterable[dict[str, Any]], normalizer, **kwargs) -> list[dict[str, Any]]:
    """Normalise every option, skipping (not failing on) malformed entries."""

    normalized: list[dict[str, Any]] = []
    for item in items:
        try:
            normalized.append(normalizer(item, **kwargs))
        except NormalizationError:
            continue
    return normalized
