from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from app.providers import experience_limiter, experience_provider
from app.providers.base import ProviderError, call_provider
from app.providers.mocks.data import currency_of
from app.providers.normalize import normalize_experience, normalize_many


async def run(parameters: dict[str, Any]) -> list[dict[str, Any]]:
    """Search activities and restaurants with opening hours and preferences."""

    query = {
        "trip_request": parameters.get("trip_request") or {},
        "preferences": parameters.get("preferences") or [],
    }
    result = await call_provider(
        experience_provider, query, timeout_s=5.0, retries=1, limiter=experience_limiter
    )
    options = normalize_many(
        result.options,
        normalize_experience,
        source=getattr(experience_provider, "source", "experience"),
        fetched_at=datetime.now(UTC).replace(tzinfo=None),
        currency=currency_of(query),
    )
    if result.partial:
        for option in options:
            option["partial"] = True
    if not options and result.error:
        raise ProviderError(result.error)
    return options
