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

        raw_prefs = list(query.get("preferences") or [])
        trip_req = query.get("trip_request") or {}
        if isinstance(trip_req, dict):
            raw_prefs.extend(trip_req.get("preferences") or [])
        prefs_lower = {str(p).strip().lower() for p in raw_prefs if str(p).strip()}

        catalog = [
            option("City Museum", "museum", 0.001, 120, "25.00", "09:00", "18:00", True),
            option("Old Town Walking Tour", "tour", -0.002, 180, "15.00", "09:00", "17:00", False),
            option("Local Food Tasting", "restaurant", 0.003, 90, "40.00", "12:00", "22:00", True,
                   is_meal=True, diet_tags=["vegetarian", "vegan"]),
            option("Riverside Park", "park", -0.005, 120, "0.00", "08:00", "20:00", False),
            option("Grand Shopping Boulevard & Boutiques", "shopping", 0.002, 150, "0.00", "10:00", "21:30", True),
            option("Designer Outlet & Fashion District", "shopping", 0.004, 150, "0.00", "10:00", "21:00", True),
            option("Historic Bazaar & Craft Shopping", "shopping", -0.001, 120, "0.00", "09:30", "20:30", True),
            option("National Art Gallery", "museum", 0.004, 120, "22.00", "10:00", "19:00", True),
            option("Historic Citadel & Panorama", "landmark", -0.003, 150, "18.00", "08:30", "17:30", False),
            option("Central Artisan Market", "market", 0.002, 90, "10.00", "09:00", "20:00", True),
            option("Botanical Gardens Walk", "park", -0.004, 120, "12.00", "08:00", "18:30", False),
            option("Traditional Cooking Class", "restaurant", 0.005, 150, "55.00", "11:00", "21:00", True,
                   is_meal=True, diet_tags=["vegetarian"]),
            option("Waterfront Sunset Cruise", "tour", -0.006, 120, "35.00", "15:00", "20:00", False),
            option("Heritage Architecture Tour", "tour", 0.002, 120, "20.00", "09:30", "17:00", False),
            option("Contemporary Design Pavilion", "museum", 0.006, 90, "16.00", "10:00", "18:00", True),
            option("Evening Cultural Theater", "culture", 0.003, 120, "45.00", "17:00", "22:00", True),
            option("Neighborhood Café & Bakery Hop", "restaurant", -0.001, 90, "24.00", "09:00", "19:00", True,
                   is_meal=True, diet_tags=["vegetarian", "vegan"]),
            option("Thermal Spa & Wellness Lounge", "wellness", 0.005, 120, "65.00", "09:00", "21:00", True),
        ]

        # Ensure any custom user interest has dedicated matching activities.
        existing_text = " ".join(f"{item['name']} {item['category']}".lower() for item in catalog)
        for idx, pref in enumerate(sorted(prefs_lower)):
            if pref not in existing_text:
                title = f"{destination or 'City'} {pref.title()} Experience"
                catalog.insert(
                    0,
                    option(title, pref, 0.002 + idx * 0.001, 120, "25.00", "09:00", "20:00", True),
                )

        return catalog
