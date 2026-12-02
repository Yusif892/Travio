"""Sandbox booking adapters.

No adapter here talks to a real provider. A booking is only ever attempted by
``BookingService`` after an approval record matches the current itinerary
version.
"""
from __future__ import annotations

import hashlib
from typing import Any


class BookingError(RuntimeError):
    pass


class MockBookingAdapter:
    provider = "mock"

    def __init__(self, fail_item_ids: set[str] | None = None) -> None:
        self._fail_item_ids = set(fail_item_ids or ())

    def book(self, *, item: Any, idempotency_key: str) -> dict[str, Any]:
        item_id = str(getattr(item, "item_id", ""))
        if item_id in self._fail_item_ids or "fail" in item_id.casefold():
            raise BookingError(f"Mock provider rejected {item_id}")
        digest = hashlib.sha256(idempotency_key.encode("utf-8")).hexdigest()[:12].upper()
        return {
            "confirmation_id": f"MCK-{digest}",
            "provider": self.provider,
            "status": "confirmed",
        }
