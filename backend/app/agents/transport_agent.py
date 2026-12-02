from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from app.providers import transport_limiter, transport_provider
from app.providers.base import ProviderError, call_provider
from app.providers.mocks.data import currency_of
from app.providers.normalize import normalize_many, normalize_transport


async def run(parameters: dict[str, Any]) -> list[dict[str, Any]]:
    """Search flights, trains and transfers through the transportation provider."""

    query = {"trip_request": parameters.get("trip_request") or {}}
    result = await call_provider(
        transport_provider, query, timeout_s=5.0, retries=1, limiter=transport_limiter
    )
    options = normalize_many(
        result.options,
        normalize_transport,
        source=getattr(transport_provider, "source", "transport"),
        fetched_at=datetime.now(UTC).replace(tzinfo=None),
        currency=currency_of(query),
    )
    if result.partial:
        for option in options:
            option["partial"] = True
    if not options and result.error:
        raise ProviderError(result.error)
    return options
