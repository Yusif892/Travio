"""In-memory transportation provider used for development and tests."""
from __future__ import annotations

from typing import Any

from app.providers.mocks.data import (
    at,
    currency_of,
    destination_of,
    origin_of,
    slug,
    trip_dates,
)


class MockTransportProvider:
    source = "mock-transport"

    def search(self, query: dict[str, Any]) -> list[dict[str, Any]]:
        origin = origin_of(query)
        destination = destination_of(query)
        start, end = trip_dates(query)
        currency = currency_of(query)
        route = slug(f"{origin}-{destination}")
        options = [
            {
                "id": f"flight-out-{route}",
                "mode": "flight",
                "origin": origin,
                "destination": destination,
                "depart_at": at(start, 8, 0),
                "arrive_at": at(start, 11, 0),
                "price": "220.00",
                "currency": currency,
                "stops": 0,
            },
            {
                "id": f"flight-ret-{route}",
                "mode": "flight",
                "origin": destination,
                "destination": origin,
                "depart_at": at(end, 18, 0),
                "arrive_at": at(end, 21, 0),
                "price": "200.00",
                "currency": currency,
                "stops": 0,
            },
            {
                "id": f"train-out-{route}",
                "mode": "train",
                "origin": origin,
                "destination": destination,
                "depart_at": at(start, 7, 0),
                "arrive_at": at(start, 13, 30),
                "price": "90.00",
                "currency": currency,
                "stops": 0,
            },
        ]
        if end == start:
            # A same-day trip has no separate return leg.
            options = [option for option in options if not option["id"].startswith("flight-ret")]
        return options
