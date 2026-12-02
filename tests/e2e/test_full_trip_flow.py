"""End-to-end flow: intake -> agents -> planner -> verification -> approval ->
booking -> preferences, all through the public API."""
from __future__ import annotations

from decimal import Decimal

from app.main import app
from fastapi.testclient import TestClient

client = TestClient(app)

USER = "e2e-user"
HEADERS = {"X-User-Id": USER}
TRIP = {
    "origin": "Cairo",
    "destination": "Rome",
    "departure_date": "2027-05-01",
    "return_date": "2027-05-07",
    "budget": "1500",
    "travelers": 2,
    "preferences": ["museums", "local food"],
}


def test_full_trip_lifecycle():
    created = client.post(
        "/api/v1/trips",
        json={"request": TRIP, "message": "Plan my complete trip", "user_id": USER},
        headers=HEADERS,
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["status"] == "accepted"
    assert {task["agent"] for task in body["tasks"]} == {
        "transportation",
        "accommodation",
        "experiences",
    }
    assert all(task["status"] == "succeeded" for task in body["tasks"])
    trip_id = body["trip_id"]

    detail = client.get(f"/api/v1/trips/{trip_id}", headers=HEADERS)
    assert detail.status_code == 200, detail.text
    detail_body = detail.json()
    assert detail_body["status"] == "awaiting_approval"
    assert detail_body["verification"] is not None
    assert detail_body["itinerary"] is not None

    itinerary = client.get(f"/api/v1/trips/{trip_id}/itinerary", headers=HEADERS)
    assert itinerary.status_code == 200, itinerary.text
    itinerary_body = itinerary.json()
    assert len(itinerary_body["days"]) == 7
    assert Decimal(itinerary_body["cost"]["total"]) > 0
    version = itinerary_body["version"]

    approval = client.post(
        f"/api/v1/trips/{trip_id}/approval",
        json={"decision": "approved", "expected_version": version},
        headers=HEADERS,
    )
    assert approval.status_code == 200, approval.text
    assert approval.json()["content_hash"]

    booking = client.post(f"/api/v1/trips/{trip_id}/bookings", headers=HEADERS)
    assert booking.status_code == 200, booking.text
    booking_body = booking.json()
    assert booking_body["status"] == "confirmed"
    assert booking_body["bookings"]
    assert all(row["status"] == "confirmed" for row in booking_body["bookings"])

    preference = client.put(
        "/api/v1/preferences",
        json={
            "key": "pace",
            "value": "relaxed",
            "category": "planning",
            "trip_id": trip_id,
        },
        headers=HEADERS,
    )
    assert preference.status_code == 200, preference.text

    preferences = client.get(
        "/api/v1/preferences", params={"trip_id": trip_id}, headers=HEADERS
    )
    assert preferences.status_code == 200, preferences.text
    assert preferences.json()[0]["value"] == "relaxed"

    final = client.get(f"/api/v1/trips/{trip_id}", headers=HEADERS)
    assert final.status_code == 200, final.text
    final_body = final.json()
    assert final_body["status"] == "booked"
    assert final_body["approval"]["decision"] == "approved"
    assert final_body["bookings"]

    history = client.get("/api/v1/trips", headers=HEADERS)
    assert history.status_code == 200, history.text
    assert any(row["trip_id"] == trip_id for row in history.json())


def test_rejected_itinerary_cannot_be_booked():
    created = client.post(
        "/api/v1/trips",
        json={
            "request": TRIP,
            "message": "Plan my complete trip",
            "user_id": "reject-user",
        },
        headers={"X-User-Id": "reject-user"},
    )
    trip_id = created.json()["trip_id"]
    headers = {"X-User-Id": "reject-user"}
    itinerary = client.get(
        f"/api/v1/trips/{trip_id}/itinerary", headers=headers
    ).json()

    rejected = client.post(
        f"/api/v1/trips/{trip_id}/approval",
        json={"decision": "rejected", "expected_version": itinerary["version"]},
        headers=headers,
    )
    assert rejected.status_code == 200

    booking = client.post(f"/api/v1/trips/{trip_id}/bookings", headers=headers)
    assert booking.status_code == 409
