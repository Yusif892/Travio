from __future__ import annotations

from datetime import datetime, time, timedelta
from decimal import Decimal

from app.planner.models import ItemKind, ScheduledItem
from app.planner.service import Planner
from app.verification.service import make_verifier, verify_items, verify_plan

from tests.factories import make_planning, make_trip


def _item(**overrides) -> ScheduledItem:
    values = {
        "item_id": "item-1",
        "kind": ItemKind.ACTIVITY,
        "title": "Museum",
        "start": datetime(2026, 5, 1, 10, 0),
        "end": datetime(2026, 5, 1, 12, 0),
        "amount": Decimal("10.00"),
        "currency": "EUR",
    }
    values.update(overrides)
    return ScheduledItem(**values)


def test_verify_items_passes_valid_item():
    outcomes = verify_items([_item()])
    assert outcomes["item-1"]["passed"] is True
    assert outcomes["item-1"]["reason"] is None


def test_verify_items_rejects_bad_duration():
    outcomes = verify_items([_item(end=datetime(2026, 5, 1, 9, 0))])
    assert outcomes["item-1"]["passed"] is False
    assert "ends before" in outcomes["item-1"]["reason"]


def test_verify_items_rejects_negative_amount_and_bad_currency():
    outcomes = verify_items(
        [_item(amount=Decimal("-1.00"), currency="EURO")]
    )
    reason = outcomes["item-1"]["reason"]
    assert "negative" in reason
    assert "currency" in reason


def test_verify_plan_detects_outside_opening_hours():
    planning = make_planning()
    plan = Planner().plan(planning, trip_id="trip-1")
    activity = next(
        item for day in plan.days for item in day.items if item.kind is ItemKind.ACTIVITY
    )
    activity.start = datetime.combine(activity.start.date(), time(23, 0))
    activity.end = activity.start + timedelta(minutes=30)

    result = verify_plan(plan, planning)

    assert not result.passed
    assert any(issue.code == "OUTSIDE_HOURS" for issue in result.issues)


def test_verify_plan_detects_budget_exceeded():
    planning = make_planning(trip=make_trip(budget=Decimal("1.00")))
    plan = Planner().plan(planning, trip_id="trip-1")

    result = verify_plan(plan, planning)

    assert not result.passed
    assert any(issue.code == "BUDGET_EXCEEDED" for issue in result.issues)


def test_make_verifier_checks_trip_dates():
    planning = make_planning()
    verifier = make_verifier(planning)
    outside = _item(
        start=datetime(2026, 4, 1, 10, 0),
        end=datetime(2026, 4, 1, 11, 0),
    )

    outcomes = verifier([outside])

    assert outcomes["item-1"]["passed"] is False
    assert "outside the trip dates" in outcomes["item-1"]["reason"]
