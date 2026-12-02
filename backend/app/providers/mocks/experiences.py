"""In-memory experience provider used for development and tests."""
from __future__ import annotations

from typing import Any

from app.providers.mocks.data import city_coordinates, currency_of, destination_of, slug


class MockExperienceProvider:
    source = "mock-experience"

    def search(self, query: dict[str, Any]) -> list[dict[str, Any]]:
        destination = destination_of(query)
        currency = currency_of(query)
        lat, lng = city_coordinates(destination)
        route = slug(destination)

        def option(
            name: str,
            category: str,
            offset: float,
            duration: int,
            price: str,
            opens: str,
            closes: str,
            indoor: bool,
            *,
            is_meal: bool = False,
            diet_tags: list[str] | None = None,
        ) -> dict[str, Any]:
            return {
                "id": f"{slug(name)}-{route}",
                "name": name,
                "category": category,
                "lat": round(lat + offset, 4),
                "lng": round(lng + offset, 4),
                "opening_hours": [[opens, closes]],
                "duration_minutes": duration,
                "price": price,
                "currency": currency,
                "indoor": indoor,
                "is_meal": is_meal,
                "diet_tags": diet_tags or [],
            }

        return [
            option("City Museum", "museum", 0.001, 120, "25.00", "09:00", "18:00", True),
            option("Old Town Walking Tour", "tour", -0.002, 180, "15.00", "09:00", "17:00", False),
            option("Local Food Tasting", "restaurant", 0.003, 90, "40.00", "12:00", "22:00", True,
                   is_meal=True, diet_tags=["vegetarian", "vegan"]),
            option("Riverside Park", "park", -0.005, 120, "0.00", "08:00", "20:00", False),
        ]
