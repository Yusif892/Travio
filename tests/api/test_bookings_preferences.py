from __future__ import annotations

from app.main import app
from fastapi.testclient import TestClient

client = TestClient(app)

TRIP = {
    "origin": "Cairo",
    "destination": "Rome",
    "departure_date": "2027-05-01",
    "return_date": "2027-05-07",
    "budget": "1500",
    "travelers": 2,
    "preferences": ["museums", "local food"],
}


def _create_trip(user: str = "flow-user") -> str:
    response = client.post(
        "/api/v1/trips",
        json={"request": TRIP, "message": "Plan my complete trip", "user_id": user},
        headers={"X-User-Id": user},
    )
    assert response.status_code == 201, response.text
    assert response.json()["status"] == "accepted"
    return response.json()["trip_id"]


def test_trip_detail_and_list_include_planning_state():
    trip_id = _create_trip("history-user")
    detail = client.get(f"/api/v1/trips/{trip_id}", headers={"X-User-Id": "history-user"})
    assert detail.status_code == 200, detail.text
    assert detail.json()["status"] == "awaiting_approval"
    assert detail.json()["itinerary"] is not None

    listing = client.get("/api/v1/trips", headers={"X-User-Id": "history-user"})
    assert listing.status_code == 200, listing.text
    assert any(row["trip_id"] == trip_id for row in listing.json())


def test_approval_then_booking_is_idempotent():
    trip_id = _create_trip("book-user")
    headers = {"X-User-Id": "book-user"}
    itinerary = client.get(
        f"/api/v1/trips/{trip_id}/itinerary", headers=headers
    ).json()

    approval = client.post(
        f"/api/v1/trips/{trip_id}/approval",
        json={"decision": "approved", "expected_version": itinerary["version"]},
        headers=headers,
    )
    assert approval.status_code == 200, approval.text
    assert approval.json()["itinerary_version"] == itinerary["version"]

    first = client.post(f"/api/v1/trips/{trip_id}/bookings", headers=headers)
    assert first.status_code == 200, first.text
    assert first.json()["bookings"]

    second = client.post(f"/api/v1/trips/{trip_id}/bookings", headers=headers)
    assert second.status_code == 200, second.text
    assert len(second.json()["bookings"]) == len(first.json()["bookings"])

    listing = client.get(f"/api/v1/trips/{trip_id}/bookings", headers=headers)
    assert listing.status_code == 200, listing.text
    assert len(listing.json()) == len(first.json()["bookings"])


def test_booking_requires_matching_approval():
    trip_id = _create_trip("no-approval-user")
    headers = {"X-User-Id": "no-approval-user"}
    response = client.post(f"/api/v1/trips/{trip_id}/bookings", headers=headers)
    assert response.status_code == 409
    assert "approval" in response.json()["detail"].lower()


def test_stale_approval_version_is_rejected():
    trip_id = _create_trip("stale-user")
    headers = {"X-User-Id": "stale-user"}
    response = client.post(
        f"/api/v1/trips/{trip_id}/approval",
        json={"decision": "approved", "expected_version": 99},
        headers=headers,
    )
    assert response.status_code == 409


def test_preferences_round_trip():
    headers = {"X-User-Id": "pref-user"}
    created = client.put(
        "/api/v1/preferences",
        json={"key": "diet", "value": "vegetarian", "category": "food"},
        headers=headers,
    )
    assert created.status_code == 200, created.text
    assert created.json()["key"] == "diet"

    trip_id = _create_trip("pref-user")
    trip_entry = client.put(
        "/api/v1/preferences",
        json={"key": "diet", "value": "vegan", "category": "food", "trip_id": trip_id},
        headers=headers,
    )
    assert trip_entry.status_code == 200, trip_entry.text

    global_entries = client.get("/api/v1/preferences", headers=headers)
    assert global_entries.status_code == 200, global_entries.text
    assert [entry["value"] for entry in global_entries.json()] == ["vegetarian"]

    trip_entries = client.get(
        "/api/v1/preferences", params={"trip_id": trip_id}, headers=headers
    )
    assert trip_entries.status_code == 200, trip_entries.text
    assert [entry["value"] for entry in trip_entries.json()] == ["vegan"]

    deleted = client.delete("/api/v1/preferences/diet", headers=headers)
    assert deleted.status_code == 204

    after = client.get("/api/v1/preferences", headers=headers)
    assert after.json() == []
