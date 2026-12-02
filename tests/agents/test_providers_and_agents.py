from __future__ import annotations

import asyncio
from datetime import datetime
from decimal import Decimal

import pytest
from app.agents import accommodation_agent, experiences_agent, transport_agent
from app.providers.base import ProviderError
from app.providers.normalize import NormalizationError, normalize_transport

TRIP = {
    "origin": "Cairo",
    "destination": "Rome",
    "departure_date": "2027-05-01",
    "return_date": "2027-05-07",
    "budget": "1500",
    "travelers": 2,
    "currency": "EUR",
}


def test_transport_agent_returns_normalized_options():
    options = asyncio.run(transport_agent.run({"trip_request": TRIP}))

    assert len(options) >= 2
    for option in options:
        assert option["id"]
        assert isinstance(option["depart_at"], datetime)
        assert option["arrive_at"] > option["depart_at"]
        assert option["currency"] == "EUR"
        assert option["source"]
        assert isinstance(option["fetched_at"], datetime)


def test_accommodation_total_matches_nightly_times_nights():
    options = asyncio.run(accommodation_agent.run({"trip_request": TRIP}))

    assert options
    for option in options:
        nights = (option["check_out"].date() - option["check_in"].date()).days
        expected = (option["nightly_price"] * nights).quantize(Decimal("0.01"))
        assert option["total_price"] == expected
        assert option["cancellation_terms"]


def test_experience_agent_returns_opening_hours_and_flags():
    options = asyncio.run(experiences_agent.run({"trip_request": TRIP}))

    assert options
    for option in options:
        assert option["opening_hours"]
        assert option["duration_minutes"] > 0
        assert isinstance(option["indoor"], bool)


def test_normalizer_rejects_arrival_before_departure():
    with pytest.raises(NormalizationError):
        normalize_transport(
            {
                "id": "bad",
                "depart_at": datetime(2027, 5, 1, 12, 0),
                "arrive_at": datetime(2027, 5, 1, 11, 0),
                "price": "10.00",
            },
            source="test",
            fetched_at=datetime(2027, 4, 1),
            currency="EUR",
        )


def test_partial_provider_result_is_preserved(monkeypatch):
    class PartialProvider:
        source = "partial"

        def search(self, query):
            raise ProviderError(
                "provider degraded",
                partial_options=[
                    {
                        "id": "partial-flight",
                        "mode": "flight",
                        "origin": "Cairo",
                        "destination": "Rome",
                        "depart_at": datetime(2027, 5, 1, 8, 0),
                        "arrive_at": datetime(2027, 5, 1, 11, 0),
                        "price": "100.00",
                    }
                ],
            )

    monkeypatch.setattr(transport_agent, "transport_provider", PartialProvider())
    options = asyncio.run(transport_agent.run({"trip_request": TRIP}))

    assert len(options) == 1
    assert options[0]["partial"] is True


def test_total_provider_failure_raises(monkeypatch):
    class FailingProvider:
        source = "failing"

        def search(self, query):
            raise ProviderError("provider down")

    monkeypatch.setattr(transport_agent, "transport_provider", FailingProvider())
    with pytest.raises(ProviderError):
        asyncio.run(transport_agent.run({"trip_request": TRIP}))
