from __future__ import annotations

from decimal import Decimal

from app.api.deps import get_trip_repository
from app.main import app
from fastapi.testclient import TestClient

TRIP = {
    "origin": "Cairo",
    "destination": "Rome",
    "departure_date": "2027-05-01",
    "return_date": "2027-05-07",
    "budget": "1500",
    "travelers": 2,
    "preferences": ["museums", "local food"],
}


class EmptyRepository:
    def load_state(self, trip_id: str):
        return None

    def save_itinerary(self, trip_id: str, itinerary) -> None:
        raise AssertionError("in-memory fallback should be used")


def _client() -> TestClient:
    app.dependency_overrides[get_trip_repository] = lambda: EmptyRepository()
    return TestClient(app)


def test_completed_trip_plans_and_serves_itinerary_from_memory():
    client = _client()
    try:
        created = client.post(
            "/api/v1/trips",
            json={"request": TRIP, "message": "Plan my complete trip"},
        )
        assert created.status_code == 201
        trip_id = created.json()["trip_id"]

        itinerary = client.get(f"/api/v1/trips/{trip_id}/itinerary")
    finally:
        app.dependency_overrides.clear()

    assert itinerary.status_code == 200
    body = itinerary.json()
    assert body["trip_id"] == trip_id
    assert body["currency"] == "USD"
    assert len(body["days"]) == 7
    assert Decimal(body["cost"]["total"]) > 0
