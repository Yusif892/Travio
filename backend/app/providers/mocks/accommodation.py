"""In-memory accommodation provider used for development and tests."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from app.providers.mocks.data import (
    at,
    city_coordinates,
    currency_of,
    destination_of,
    slug,
    trip_dates,
)


class MockAccommodationProvider:
    source = "mock-accommodation"

    def search(self, query: dict[str, Any]) -> list[dict[str, Any]]:
        destination = destination_of(query)
        start, end = trip_dates(query)
        currency = currency_of(query)
        lat, lng = city_coordinates(destination)
        check_in = at(start, 15, 0)
        check_out = at(end, 11, 0)
        if check_out <= check_in:
            check_out = check_in + timedelta(days=1)
        nights = max((check_out.date() - check_in.date()).days, 1)
        route = slug(destination)

        def option(name: str, nightly: str, offset: float, terms: str) -> dict[str, Any]:
            nightly_price = float(nightly)
            return {
                "id": f"{slug(name)}-{route}",
                "name": name,
                "lat": round(lat + offset, 4),
                "lng": round(lng + offset, 4),
                "nightly_price": nightly,
                "total_price": f"{nightly_price * nights:.2f}",
                "currency": currency,
                "check_in": check_in,
                "check_out": check_out,
                "cancellation_terms": terms,
            }

        return [
            option("Central Hotel", "120.00", 0.002, "Free cancellation until 24h before check-in"),
            option("Budget Inn", "80.00", -0.004, "Non-refundable"),
            option("Grand Palace", "220.00", 0.005, "Free cancellation until 48h before check-in"),
        ]
