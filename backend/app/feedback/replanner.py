from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from app.feedback.models import (
    FeedbackAction,
    FeedbackIntent,
    FeedbackTarget,
    ReplanResult,
)
from app.feedback.router import route_feedback
from app.planner.conflicts import detect_conflicts
from app.planner.costs import compute_costs, item_amount, quantize_money
from app.planner.estimates import estimate_duration_minutes
from app.planner.explanations import fallback_explanation
from app.planner.models import (
    DayPlan,
    ItemKind,
    Itinerary,
    PlanExplanation,
    ScheduledItem,
    UnscheduledActivity,
)
from app.planner.planning_input import PlanningInput
from app.planner.utils import get_value, to_geo
from app.planner.validation import validate_planning_input

STOPWORDS = {
    "the", "a", "an", "and", "or", "to", "for", "of", "my", "please", "this",
    "that", "it", "we", "i", "want", "would", "like", "change", "make", "cancel",
}


def _outcome(outcome: Any) -> tuple[bool, str | None]:
    if outcome is None:
        return False, "no verification result"
    if isinstance(outcome, bool):
        return outcome, None if outcome else "rejected by verification"
    if isinstance(outcome, Mapping):
        return bool(outcome.get("passed")), outcome.get("reason")
    return bool(getattr(outcome, "passed", False)), getattr(outcome, "reason", None)


class Replanner:
    """Applies the smallest possible change and re-verifies only what changed."""

    def __init__(self, verifier: Any = None) -> None:
        self._verifier = verifier

    def replan(
        self,
        *,
        itinerary: Itinerary,
        planning: PlanningInput,
        intent: FeedbackIntent,
    ) -> ReplanResult:
        validate_planning_input(planning)
        affected = route_feedback(intent)
        if intent.ambiguous:
            return self._unchanged(
                itinerary,
                intent,
                notes=["Feedback needs clarification before replanning."],
                needs_clarification=True,
                clarification=intent.clarification,
            )

        if intent.action is FeedbackAction.RATING:
            return self._unchanged(
                itinerary,
                intent,
                notes=[
                    (
                        f"Rating {intent.rating or 'received'} recorded for this trip. "
                        "Long-term preferences are updated by the memory store."
                    )
                ],
                approval_required=False,
            )

        if intent.action is FeedbackAction.CHEAPER:
            if intent.target is FeedbackTarget.ACCOMMODATION:
                return self._cheaper_lodging(itinerary, planning, intent, affected)
            if intent.target is FeedbackTarget.TRANSPORT:
                return self._cheaper_transport(itinerary, planning, intent, affected)
            if intent.target in (FeedbackTarget.ITINERARY, FeedbackTarget.UNKNOWN):
                result = self._cheaper_lodging(itinerary, planning, intent, affected)
                if result.changed_days:
                    return result
                return self._cheaper_transport(itinerary, planning, intent, affected)

        if intent.action is FeedbackAction.CLEAR_DAY:
            return self._clear_day(itinerary, planning, intent, affected)

        if intent.action is FeedbackAction.CANCEL and intent.target is FeedbackTarget.EXPERIENCE:
            return self._cancel_activity(itinerary, planning, intent, affected)

        if intent.action is FeedbackAction.WEATHER:
            return self._weather_swap(itinerary, planning, intent, affected)

        if intent.action is FeedbackAction.ADD:
            return self._add_activity(itinerary, planning, intent, affected)

        if intent.action is FeedbackAction.PACE:
            return self._adjust_pace(itinerary, planning, intent, affected)

        if intent.action is FeedbackAction.MOVE:
            return self._unchanged(
                itinerary,
                intent,
                notes=["Specify the item and target date (YYYY-MM-DD) to reschedule it."],
                needs_clarification=True,
                clarification="Which day and activity should I move?",
            )

        if intent.action is FeedbackAction.UPGRADE:
            if intent.target is FeedbackTarget.ACCOMMODATION:
                return self._upgrade_lodging(itinerary, planning, intent, affected)
            if intent.target is FeedbackTarget.TRANSPORT:
                return self._upgrade_transport(itinerary, planning, intent, affected)
            result = self._upgrade_lodging(itinerary, planning, intent, affected)
            if result.changed_days:
                return result
            return self._upgrade_transport(itinerary, planning, intent, affected)

        return self._unchanged(itinerary, intent, notes=["No applicable change was found."])

    # ------------------------------------------------------------------ helpers

    def _unchanged(
        self,
        itinerary: Itinerary,
        intent: FeedbackIntent,
        *,
        notes: list[str],
        needs_clarification: bool = False,
        clarification: str | None = None,
        approval_required: bool = False,
    ) -> ReplanResult:
        return ReplanResult(
            itinerary=itinerary,
            affected_task_ids=route_feedback(intent),
            changed_days=[],
            unchanged_days=[day.date for day in itinerary.days],
            approval_required=approval_required,
            needs_clarification=needs_clarification,
            clarification=clarification,
            notes=notes,
        )

    def _travelers(self, planning: PlanningInput) -> int:
        return max(1, int(get_value(planning.trip, "travelers", 1) or 1))

    def _lodging_total(self, option: Any, planning: PlanningInput) -> Decimal | None:
        total = get_value(option, "total_price", None)
        if total is not None:
            return quantize_money(Decimal(total))
        nightly = get_value(option, "nightly_price", None)
        if nightly is None:
            return None
        start = get_value(planning.trip, "start_date")
        end = get_value(planning.trip, "end_date")
        nights = max((end - start).days, 1)
        return quantize_money(Decimal(nightly) * nights)

    def _verify(self, items: Sequence[ScheduledItem]) -> tuple[list[str], list[str]]:
        if not items:
            return [], []
        if self._verifier is None:
            return [item.item_id for item in items], []
        try:
            outcomes = self._verifier(items)
        except Exception as exc:  # verifier failure is a failed verification, not a crash
            return [item.item_id for item in items], [f"verifier error: {exc}"]
        ids: list[str] = []
        failures: list[str] = []
        for item in items:
            ids.append(item.item_id)
            passed, reason = _outcome(outcomes.get(item.item_id))
            if not passed:
                failures.append(f"{item.item_id}: {reason or 'rejected'}")
        return ids, failures

    def _finalize(
        self,
        original: Itinerary,
        days: list[DayPlan],
        planning: PlanningInput,
        changed: set[date],
    ) -> ReplanResult:
        currency = original.currency
        cost = compute_costs(planning.trip, days, currency)
        updated = original.model_copy(deep=True)
        updated.version = original.version + 1
        updated.days = days
        updated.cost = cost
        updated.conflicts = detect_conflicts(updated, planning)

        previous = {explanation.item_id: explanation for explanation in original.explanations}
        explanations: list[PlanExplanation] = []
        for day in days:
            for item in day.items:
                if item.explanation is None:
                    explanation = previous.get(item.item_id) or fallback_explanation(item)
                    item.explanation = explanation.text
                source = previous.get(item.item_id)
                citations = source.cites if source is not None else fallback_explanation(item).cites
                explanations.append(
                    PlanExplanation(
                        item_id=item.item_id,
                        text=item.explanation or "",
                        cites=list(citations),
                    )
                )
        updated.explanations = explanations

        changed_days = sorted(day for day in changed if updated.day(day) is not None)
        return ReplanResult(
            itinerary=updated,
            changed_days=changed_days,
            unchanged_days=[day.date for day in original.days if day.date not in set(changed_days)],
            approval_required=True,
        )

    def _replace_transport_item(
        self,
        item: ScheduledItem,
        option: Any,
        planning: PlanningInput,
    ) -> ScheduledItem:
        price = get_value(option, "price", None)
        amount, unit, is_estimate = item_amount(
            ItemKind.TRANSPORT, price, self._travelers(planning)
        )
        mode = str(get_value(option, "mode", "transport")).title()
        origin = get_value(option, "origin", "")
        destination = get_value(option, "destination", "")
        return ScheduledItem(
            item_id=str(get_value(option, "id")),
            source_id=str(get_value(option, "id")),
            kind=ItemKind.TRANSPORT,
            title=f"{mode}: {origin} → {destination}".strip(": "),
            start=get_value(option, "depart_at"),
            end=get_value(option, "arrive_at"),
            unit_price=price if price is not None else unit,
            quantity=self._travelers(planning),
            amount=amount,
            currency=str(get_value(option, "currency", planning.trip.currency)),
            is_estimate=is_estimate,
            category="transport",
        )

    @staticmethod
    def _normalized_route_part(value: Any) -> str:
        return " ".join(str(value or "").casefold().split())

    def _transport_route(self, item: ScheduledItem, planning: PlanningInput) -> tuple[str, str] | None:
        source_id = item.source_id or item.item_id
        for option in planning.transport:
            if str(get_value(option, "id", "")) == str(source_id):
                origin = self._normalized_route_part(get_value(option, "origin"))
                destination = self._normalized_route_part(get_value(option, "destination"))
                if origin and destination:
                    return origin, destination

        if "→" in item.title:
            origin, destination = item.title.split("→", 1)
            origin = self._normalized_route_part(origin.rsplit(":", 1)[-1])
            destination = self._normalized_route_part(destination)
            if origin and destination:
                return origin, destination

        trip_origin = self._normalized_route_part(get_value(planning.trip, "origin"))
        trip_destination = self._normalized_route_part(get_value(planning.trip, "destination"))
        start_date = get_value(planning.trip, "start_date")
        end_date = get_value(planning.trip, "end_date")
        if trip_origin and trip_destination:
            if item.start.date() == start_date:
                return trip_origin, trip_destination
            if item.start.date() == end_date:
                return trip_destination, trip_origin
        return None

    def _matches_transport_route(
        self, item: ScheduledItem, option: Any, planning: PlanningInput
    ) -> bool:
        expected = self._transport_route(item, planning)
        candidate = (
            self._normalized_route_part(get_value(option, "origin")),
            self._normalized_route_part(get_value(option, "destination")),
        )
        return expected is not None and candidate == expected

    def _cheaper_transport(
        self,
        itinerary: Itinerary,
        planning: PlanningInput,
        intent: FeedbackIntent,
        affected: list[str],
    ) -> ReplanResult:
        percentage = intent.percentage or Decimal("0.20")
        days = [day.model_copy(deep=True) for day in itinerary.days]
        used = {
            item.source_id
            for day in itinerary.days
            for item in day.items
            if item.kind is ItemKind.TRANSPORT
        }
        replacements: list[ScheduledItem] = []
        changed: set[date] = set()

        for day in days:
            for index, item in enumerate(day.items):
                if item.kind is not ItemKind.TRANSPORT:
                    continue
                cap = quantize_money(item.amount * (Decimal(1) - percentage))
                candidates = []
                for option in planning.transport:
                    option_id = str(get_value(option, "id"))
                    if option_id in used:
                        continue
                    if not self._matches_transport_route(item, option, planning):
                        continue
                    depart_at = get_value(option, "depart_at", None)
                    if depart_at is None or depart_at.date() != item.start.date():
                        continue
                    price = get_value(option, "price", None)
                    if price is None:
                        continue
                    candidate_amount, _, _ = item_amount(
                        ItemKind.TRANSPORT, price, self._travelers(planning)
                    )
                    if candidate_amount > cap:
                        continue
                    candidates.append((candidate_amount, option))
                if not candidates:
                    continue
                _, option = min(
                    candidates,
                    key=lambda entry: (
                        entry[0],
                        str(get_value(entry[1], "id")),
                    ),
                )
                new_item = self._replace_transport_item(item, option, planning)
                day.items[index] = new_item
                replacements.append(new_item)
                changed.add(day.date)
                used.add(str(get_value(option, "id")))

        if not replacements:
            return self._unchanged(
                itinerary,
                intent,
                notes=["No cheaper transport option was found for the affected days."],
            )

        reverified, failures = self._verify(replacements)
        if failures:
            return self._unchanged(
                itinerary,
                intent,
                notes=["Transport change was not applied because verification failed."],
            )
        result = self._finalize(itinerary, days, planning, changed)
        result.affected_task_ids = affected
        result.reverified_item_ids = reverified
        result.verification_failures = failures
        return result

    def _upgrade_transport(
        self,
        itinerary: Itinerary,
        planning: PlanningInput,
        intent: FeedbackIntent,
        affected: list[str],
    ) -> ReplanResult:
        days = [day.model_copy(deep=True) for day in itinerary.days]
        used = {
            item.source_id
            for day in itinerary.days
            for item in day.items
            if item.kind is ItemKind.TRANSPORT
        }
        replacements: list[ScheduledItem] = []
        changed: set[date] = set()

        for day in days:
            for index, item in enumerate(day.items):
                if item.kind is not ItemKind.TRANSPORT:
                    continue
                candidates = []
                for option in planning.transport:
                    option_id = str(get_value(option, "id"))
                    if option_id in used:
                        continue
                    if not self._matches_transport_route(item, option, planning):
                        continue
                    depart_at = get_value(option, "depart_at", None)
                    if depart_at is None or depart_at.date() != item.start.date():
                        continue
                    price = get_value(option, "price", None)
                    if price is None:
                        continue
                    total_amount, _, _ = item_amount(
                        ItemKind.TRANSPORT, price, self._travelers(planning)
                    )
                    if total_amount > item.amount:
                        candidates.append((total_amount, option_id, option))
                if not candidates:
                    continue
                _, new_id, chosen = max(candidates, key=lambda entry: (entry[0], entry[1]))
                replacement = self._replace_transport_item(item, chosen, planning)
                day.items[index] = replacement
                used.add(new_id)
                replacements.append(replacement)
                changed.add(day.date)

        if not replacements:
            return self._unchanged(
                itinerary,
                intent,
                notes=["No higher-tier transport option was available to upgrade to."],
            )
        reverified, failures = self._verify(replacements)
        if failures:
            return self._unchanged(
                itinerary,
                intent,
                notes=["Transport upgrade was not applied because verification failed."],
            )
        result = self._finalize(itinerary, days, planning, changed)
        result.affected_task_ids = affected
        result.reverified_item_ids = reverified
        result.verification_failures = failures
        result.notes = ["Upgraded transport to a higher-tier verified option."]
        return result

    def _cheaper_lodging(
        self,
        itinerary: Itinerary,
        planning: PlanningInput,
        intent: FeedbackIntent,
        affected: list[str],
    ) -> ReplanResult:
        return self._swap_lodging(itinerary, planning, intent, affected, upgrade=False)

    def _upgrade_lodging(
        self,
        itinerary: Itinerary,
        planning: PlanningInput,
        intent: FeedbackIntent,
        affected: list[str],
    ) -> ReplanResult:
        return self._swap_lodging(itinerary, planning, intent, affected, upgrade=True)

    def _swap_lodging(
        self,
        itinerary: Itinerary,
        planning: PlanningInput,
        intent: FeedbackIntent,
        affected: list[str],
        *,
        upgrade: bool,
    ) -> ReplanResult:
        current_sources = {
            item.source_id
            for day in itinerary.days
            for item in day.items
            if item.kind is ItemKind.LODGING and item.source_id
        }
        if not current_sources:
            return self._unchanged(itinerary, intent, notes=["No lodging on the itinerary to change."])
        current_total = sum(
            (item.amount for day in itinerary.days for item in day.items
             if item.kind is ItemKind.LODGING),
            Decimal("0.00"),
        )
        percentage = intent.percentage or Decimal("0.20")
        cap = quantize_money(current_total * (Decimal(1) - percentage))

        candidates = []
        for option in planning.lodging:
            option_id = str(get_value(option, "id"))
            if option_id in current_sources:
                continue
            if not self._lodging_covers_trip(option, planning):
                continue
            total = self._lodging_total(option, planning)
            if total is None:
                continue
            if (upgrade and total > current_total) or (not upgrade and total <= cap):
                candidates.append((total, option_id, option))
        if not candidates:
            return self._unchanged(
                itinerary,
                intent,
                notes=[
                    "No higher-tier lodging option was available to upgrade to."
                    if upgrade
                    else f"No lodging option at or below {cap} {itinerary.currency} was found."
                ],
            )
        _, new_id, option = (
            max(candidates, key=lambda entry: (entry[0], entry[1]))
            if upgrade
            else min(candidates, key=lambda entry: (entry[0], entry[1]))
        )
        total = self._lodging_total(option, planning)
        amount, unit, is_estimate = item_amount(ItemKind.LODGING, total, 1)
        new_name = str(get_value(option, "name", "Lodging"))
        point = to_geo(get_value(option, "lat", None), get_value(option, "lng", None))
        currency = str(get_value(option, "currency", itinerary.currency))

        days = [day.model_copy(deep=True) for day in itinerary.days]
        replacements: list[ScheduledItem] = []
        changed: set[date] = set()
        for day in days:
            for index, item in enumerate(day.items):
                if item.kind is not ItemKind.LODGING or item.source_id not in current_sources:
                    continue
                is_checkout = "checkout" in item.item_id
                new_item = item.model_copy(
                    update={
                        "item_id": f"{'checkout' if is_checkout else 'checkin'}:{new_id}",
                        "source_id": new_id,
                        "title": f"{'Check out' if is_checkout else 'Check in'}: {new_name}",
                        "location": point,
                        "currency": currency,
                        "unit_price": Decimal("0.00") if is_checkout else unit,
                        "quantity": 0 if is_checkout else 1,
                        "amount": Decimal("0.00") if is_checkout else amount,
                        "is_estimate": False if is_checkout else is_estimate,
                        "explanation": None,
                    }
                )
                day.items[index] = new_item
                replacements.append(new_item)
                changed.add(day.date)
                if is_checkout:
                    pass

        reverified, failures = self._verify(replacements)
        if failures:
            return self._unchanged(
                itinerary,
                intent,
                notes=["Lodging change was not applied because verification failed."],
            )
        result = self._finalize(itinerary, days, planning, changed)
        result.affected_task_ids = affected
        result.reverified_item_ids = reverified
        result.verification_failures = failures
        return result

    @staticmethod
    def _lodging_covers_trip(option: Any, planning: PlanningInput) -> bool:
        check_in = get_value(option, "check_in", None)
        check_out = get_value(option, "check_out", None)
        trip_start = get_value(planning.trip, "start_date", None)
        trip_end = get_value(planning.trip, "end_date", None)
        if not all((check_in, check_out, trip_start, trip_end)):
            return False
        check_in_date = check_in.date() if hasattr(check_in, "date") else check_in
        check_out_date = check_out.date() if hasattr(check_out, "date") else check_out
        return check_in_date <= trip_start and check_out_date >= trip_end

    def _find_activity(self, itinerary: Itinerary, intent: FeedbackIntent) -> ScheduledItem | None:
        if intent.item_id:
            matches = [
                item
                for day in itinerary.days
                for item in day.items
                if intent.item_id in (item.item_id, item.source_id)
            ]
            return matches[0] if len(matches) == 1 and matches[0].kind is ItemKind.ACTIVITY else None
        target_date = self._resolve_target_date(itinerary, intent)
        candidates = [
            item
            for day in itinerary.days
            if target_date is None or day.date == target_date
            for item in day.items
            if item.kind is ItemKind.ACTIVITY
        ]
        words = [
            word for word in intent.raw_text.lower().replace("'", " ").split()
            if len(word) > 3 and word not in STOPWORDS
            and word not in {"activity", "activities", "experience", "experiences"}
        ]
        if words:
            scored = [
                (sum(1 for word in words if word in item.title.casefold()), item)
                for item in candidates
            ]
            best_score = max((score for score, _ in scored), default=0)
            matches = [item for score, item in scored if score == best_score and score > 0]
            return matches[0] if len(matches) == 1 else None
        return candidates[0] if len(candidates) == 1 else None

    def _build_activity(
        self,
        option: Any,
        start: Any,
        planning: PlanningInput,
        duration_minutes: int | None = None,
    ) -> ScheduledItem:
        duration = duration_minutes
        if duration is None:
            duration, _ = estimate_duration_minutes(get_value(option, "duration_minutes", None))
        price = get_value(option, "price", None)
        amount, unit, is_estimate = item_amount(
            ItemKind.ACTIVITY, price, self._travelers(planning)
        )
        return ScheduledItem(
            item_id=str(get_value(option, "id")),
            source_id=str(get_value(option, "id")),
            kind=ItemKind.ACTIVITY,
            title=str(get_value(option, "name", "Activity")),
            start=start,
            end=start + timedelta(minutes=duration),
            location=to_geo(get_value(option, "lat", None), get_value(option, "lng", None)),
            unit_price=price if price is not None else unit,
            quantity=self._travelers(planning),
            amount=amount,
            currency=str(get_value(option, "currency", planning.trip.currency)),
            is_estimate=is_estimate,
            category=str(get_value(option, "category", "activity")) or "activity",
        )

    def _unused_experiences(
        self, itinerary: Itinerary, planning: PlanningInput
    ) -> list[Any]:
        used = {
            item.source_id
            for day in itinerary.days
            for item in day.items
            if item.kind is ItemKind.ACTIVITY
        }
        return [
            option
            for option in planning.experiences
            if str(get_value(option, "id")) not in used
        ]

    def _cancel_activity(
        self,
        itinerary: Itinerary,
        planning: PlanningInput,
        intent: FeedbackIntent,
        affected: list[str],
    ) -> ReplanResult:
        target = self._find_activity(itinerary, intent)
        if target is None:
            return self._unchanged(
                itinerary,
                intent,
                notes=["No unique activity matched the request; nothing was removed."],
                needs_clarification=True,
                clarification="Which activity should I cancel? Include its name or trip day.",
            )

        days = [day.model_copy(deep=True) for day in itinerary.days]
        changed: set[date] = set()
        target_day = next(day for day in days if day.date == target.start.date())
        original_index = next(
            (index for index, item in enumerate(target_day.items) if item.item_id == target.item_id),
            None,
        )
        if original_index is None:
            return self._unchanged(itinerary, intent, notes=["Activity could not be located."])
        original_item = target_day.items[original_index]
        next_item = (
            target_day.items[original_index + 1]
            if original_index + 1 < len(target_day.items)
            else None
        )
        target_day.items.pop(original_index)
        changed.add(target_day.date)

        replacements: list[ScheduledItem] = []
        failures: list[str] = []
        reverified: list[str] = []
        for option in self._unused_experiences(itinerary, planning):
            candidate = self._build_activity(option, original_item.start, planning)
            if next_item is not None and candidate.end > next_item.start:
                continue
            ids, candidate_failures = self._verify([candidate])
            reverified.extend(ids)
            if candidate_failures:
                failures.extend(candidate_failures)
                continue
            target_day.items.insert(original_index, candidate)
            replacements.append(candidate)
            break

        if not replacements:
            target_day.items.sort(key=lambda item: (item.start, item.end, item.item_id))
            result = self._finalize(itinerary, days, planning, changed)
            result.itinerary.unscheduled = list(itinerary.unscheduled) + [
                UnscheduledActivity(
                    source_id=original_item.source_id or original_item.item_id,
                    title=original_item.title,
                    reason="Cancelled by the traveler and no verified replacement was available.",
                    day=target_day.date,
                )
            ]
            result.itinerary.conflicts = detect_conflicts(result.itinerary, planning)
            result.affected_task_ids = affected
            result.reverified_item_ids = reverified
            result.verification_failures = failures
            result.notes = ["No verified replacement was found; the item was left as a gap."]
            return result

        target_day.items.sort(key=lambda item: (item.start, item.end, item.item_id))
        result = self._finalize(itinerary, days, planning, changed)
        result.affected_task_ids = affected
        result.reverified_item_ids = reverified
        result.verification_failures = failures
        result.notes = [f"Replaced '{original_item.title}' with a verified alternative."]
        return result

    def _weather_swap(
        self,
        itinerary: Itinerary,
        planning: PlanningInput,
        intent: FeedbackIntent,
        affected: list[str],
    ) -> ReplanResult:
        option_by_id = {
            str(get_value(option, "id")): option for option in planning.experiences
        }
        target_date = self._resolve_target_date(itinerary, intent)
        target_dates = {target_date} if target_date else {
            day.date for day in itinerary.days
        }
        days = [day.model_copy(deep=True) for day in itinerary.days]
        changed: set[date] = set()
        replacements: list[ScheduledItem] = []
        failures: list[str] = []
        reverified: list[str] = []

        for day in days:
            if day.date not in target_dates:
                continue
            for index, item in enumerate(day.items):
                if item.kind is not ItemKind.ACTIVITY:
                    continue
                source = option_by_id.get(item.source_id or item.item_id)
                if source is None or bool(get_value(source, "indoor", False)):
                    continue
                used = {
                    other.source_id
                    for other_day in days
                    for other in other_day.items
                }
                for option in planning.experiences:
                    option_id = str(get_value(option, "id"))
                    if option_id in used or not bool(get_value(option, "indoor", False)):
                        continue
                    candidate = self._build_activity(option, item.start, planning)
                    ids, candidate_failures = self._verify([candidate])
                    reverified.extend(ids)
                    if candidate_failures:
                        failures.extend(candidate_failures)
                        continue
                    next_item = day.items[index + 1] if index + 1 < len(day.items) else None
                    if next_item is not None and candidate.end > next_item.start:
                        continue
                    day.items[index] = candidate
                    replacements.append(candidate)
                    changed.add(day.date)
                    used.add(option_id)
                    break

        if not replacements:
            return self._unchanged(
                itinerary,
                intent,
                notes=["No verified indoor replacement was available."],
            )
        result = self._finalize(itinerary, days, planning, changed)
        result.affected_task_ids = affected
        result.reverified_item_ids = reverified
        result.verification_failures = failures
        result.notes = ["Outdoor activities were swapped for verified indoor alternatives."]
        return result

    def _add_activity(
        self,
        itinerary: Itinerary,
        planning: PlanningInput,
        intent: FeedbackIntent,
        affected: list[str],
    ) -> ReplanResult:
        from datetime import datetime, time

        unused = self._unused_experiences(itinerary, planning)
        if not unused:
            return self._unchanged(
                itinerary,
                intent,
                notes=["All available activities are already scheduled in this itinerary."],
            )

        words = [
            word for word in intent.raw_text.lower().replace("'", " ").split()
            if len(word) > 3 and word not in STOPWORDS
        ]
        if words:
            unused = sorted(
                unused,
                key=lambda opt: sum(
                    1 for w in words
                    if w in f"{get_value(opt, 'name', '')} {get_value(opt, 'category', '')}".lower()
                ),
                reverse=True,
            )

        days = [day.model_copy(deep=True) for day in itinerary.days]
        if not days:
            return self._unchanged(itinerary, intent, notes=["No days available in the itinerary."])

        target_date = self._resolve_target_date(itinerary, intent)
        candidate_days = (
            [day for day in days if day.date == target_date]
            if target_date
            else sorted(days, key=lambda d: (d.activity_count(), d.date))
        )
        if not candidate_days:
            return self._unchanged(
                itinerary,
                intent,
                notes=[f"Requested day was not found in this {len(days)}-day itinerary."],
            )

        for target_day in candidate_days:
            last_end = max(
                (item.end for item in target_day.items if item.kind is not ItemKind.LODGING),
                default=datetime.combine(target_day.date, time(10, 0)),
            )
            slot_start = max(last_end + timedelta(minutes=30), datetime.combine(target_day.date, time(10, 0)))
            for option in unused:
                candidate = self._build_activity(option, slot_start, planning)
                if candidate.end.date() != target_day.date or candidate.end.hour >= 22:
                    continue
                ids, failures = self._verify([candidate])
                if failures:
                    continue
                target_day.items.append(candidate)
                target_day.items.sort(key=lambda item: (item.start, item.end, item.item_id))
                result = self._finalize(itinerary, days, planning, {target_day.date})
                result.affected_task_ids = affected
                result.reverified_item_ids = ids
                result.notes = [f"Added '{candidate.title}' on {target_day.date.isoformat()}."]
                return result

        return self._unchanged(
            itinerary,
            intent,
            notes=["No open time slot was available to add another verified activity."],
        )

    def _adjust_pace(
        self,
        itinerary: Itinerary,
        planning: PlanningInput,
        intent: FeedbackIntent,
        affected: list[str],
    ) -> ReplanResult:
        lowered = intent.raw_text.lower()
        want_packed = any(tok in lowered for tok in ("packed", "faster", "more", "busy"))
        if want_packed:
            return self._add_activity(itinerary, planning, intent, affected)

        days = [day.model_copy(deep=True) for day in itinerary.days]
        target_date = self._resolve_target_date(itinerary, intent)
        changed: set[date] = set()
        removed_titles: list[str] = []
        for day in days:
            if target_date and day.date != target_date:
                continue
            activities = [item for item in day.items if item.kind is ItemKind.ACTIVITY]
            if len(activities) >= 2:
                to_remove = activities[-1]
                day.items = [item for item in day.items if item.item_id != to_remove.item_id]
                changed.add(day.date)
                removed_titles.append(to_remove.title)

        if not changed:
            return self._unchanged(
                itinerary,
                intent,
                notes=["The itinerary is already at a relaxed pace (at most 1 activity per day)."],
            )

        result = self._finalize(itinerary, days, planning, changed)
        result.affected_task_ids = affected
        result.notes = [
            f"Relaxed the schedule by removing {len(removed_titles)} activity item(s): {', '.join(removed_titles)}."
        ]
        return result

    def _resolve_target_date(self, itinerary: Itinerary, intent: FeedbackIntent) -> date | None:
        if intent.target_date is not None:
            return intent.target_date
        if intent.target_day_index is not None:
            idx = intent.target_day_index - 1
            if 0 <= idx < len(itinerary.days):
                return itinerary.days[idx].date
        return None

    def _clear_day(
        self,
        itinerary: Itinerary,
        planning: PlanningInput,
        intent: FeedbackIntent,
        affected: list[str],
    ) -> ReplanResult:
        target_date = self._resolve_target_date(itinerary, intent)
        if target_date is None:
            if intent.target_day_index is not None:
                return self._unchanged(
                    itinerary,
                    intent,
                    notes=[f"Day {intent.target_day_index} is outside this {len(itinerary.days)}-day trip."],
                )
            return self._unchanged(
                itinerary,
                intent,
                notes=["Please specify which day you want to keep free (for example, 'Make Day 3 a free day')."],
                needs_clarification=True,
                clarification="Which day should be a free day with no activities?",
            )

        days = [day.model_copy(deep=True) for day in itinerary.days]
        target_day = next((day for day in days if day.date == target_date), None)
        if target_day is None:
            return self._unchanged(
                itinerary,
                intent,
                notes=[f"Day {target_date.isoformat()} was not found in the itinerary."],
            )

        removed = [item.title for item in target_day.items if item.kind is ItemKind.ACTIVITY]
        if not removed:
            return self._unchanged(
                itinerary,
                intent,
                notes=[f"{target_date.isoformat()} already has no scheduled activities."],
            )

        target_day.items = [item for item in target_day.items if item.kind is not ItemKind.ACTIVITY]
        result = self._finalize(itinerary, days, planning, {target_date})
        result.affected_task_ids = affected
        day_num = next((i + 1 for i, d in enumerate(days) if d.date == target_date), None)
        label = f"Day {day_num} ({target_date.isoformat()})" if day_num else target_date.isoformat()
        result.notes = [
            f"Cleared {len(removed)} activity item(s) on {label}: {', '.join(removed)}. It is now a free day."
        ]
        return result
