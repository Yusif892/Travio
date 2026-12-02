from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from app.api.adapters import planning_input_from_state
from app.api.deps import TripRepository, get_trip_repository, get_trip_store, get_verifier
from app.api.idempotency import (
    IdempotencyStore,
    get_idempotency_store,
    idempotency_cache_key,
    validate_idempotency_key,
)
from app.api.security import enforce_owner, get_current_user
from app.domain.enums import IntakeStatus
from app.feedback.models import FeedbackAction, FeedbackIntent, FeedbackResult, FeedbackTarget
from app.feedback.replanner import Replanner
from app.feedback.request_patch import extract_trip_patch
from app.feedback.service import FeedbackService
from app.graph.workflow import run_planning_graph
from app.planner.llm import groq_llm
from app.planner.models import Itinerary
from app.planner.utils import get_value
from app.planner.validation import PlanningValidationError
from app.services.guardrails import evaluate_intake
from app.services.orchestration import planning_orchestrator
from fastapi import APIRouter, Depends, Header, HTTPException, Path
from pydantic import BaseModel, Field, field_validator

router = APIRouter(tags=["feedback"])

TripId = Annotated[
    str,
    Path(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$"),
]


class FeedbackRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    expected_version: int | None = Field(default=None, ge=1)

    @field_validator("message")
    @classmethod
    def validate_message(cls, value: str) -> str:
        text = value.strip()
        if not text:
            raise ValueError("message cannot be blank")
        if any(ord(char) < 32 and char not in "\n\t" for char in text):
            raise ValueError("message contains control characters")
        return text


@router.post("/trips/{trip_id}/feedback", response_model=FeedbackResult)
async def submit_feedback(
    trip_id: TripId,
    payload: FeedbackRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    user: str | None = Depends(get_current_user),
    repository: TripRepository = Depends(get_trip_repository),
    verifier: Any = Depends(get_verifier),
    store: IdempotencyStore = Depends(get_idempotency_store),
    trip_store_dep: Any = Depends(get_trip_store),
) -> FeedbackResult:
    key = validate_idempotency_key(idempotency_key)
    cache_key = idempotency_cache_key(user, trip_id, key) if key else None

    state = repository.load_state(trip_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Trip not found")
    enforce_owner(state, user)

    itinerary = get_value(state, "itinerary", None)
    if itinerary is None:
        raise HTTPException(status_code=404, detail="Itinerary not found")
    if isinstance(itinerary, dict):
        itinerary = Itinerary.model_validate(itinerary)

    if cache_key is not None:
        cached = store.get(cache_key)
        if cached is not None:
            return cached

    if payload.expected_version is not None and itinerary.version != payload.expected_version:
        raise HTTPException(
            status_code=409,
            detail=(
                "Itinerary version conflict: expected "
                f"{payload.expected_version}, current {itinerary.version}"
            ),
        )

    trip_record = None
    try:
        parsed_uuid = UUID(trip_id)
    except (ValueError, AttributeError):
        parsed_uuid = None
    if parsed_uuid is not None:
        trip_record = trip_store_dep.get(parsed_uuid, user)

    if trip_record is not None:
        patch = extract_trip_patch(payload.message, trip_record.trip_request)
        if patch.has_changes:
            decision = evaluate_intake(patch.updated_request, payload.message)
            if decision.status is IntakeStatus.REJECTED:
                raise HTTPException(status_code=422, detail={"errors": [decision.message]})
            trip_record.trip_request = patch.updated_request
            trip_record.messages.append({"role": "user", "content": payload.message})
            trip_record.transport_options = []
            trip_record.lodging_options = []
            trip_record.experience_options = []
            trip_record.itinerary = None
            await run_planning_graph(trip_record, planning_orchestrator)
            if trip_record.itinerary:
                new_itinerary = Itinerary.model_validate(trip_record.itinerary)
                new_itinerary.version = itinerary.version + 1
                trip_record.itinerary = new_itinerary.model_dump(mode="json")
                trip_record.status = "awaiting_approval"
                repository.save_itinerary(trip_id, new_itinerary)
                trip_store_dep.save(trip_record)
                result = FeedbackResult(
                    itinerary=new_itinerary,
                    affected_task_ids=["transport", "accommodation", "experience"],
                    changed_days=[day.date for day in new_itinerary.days],
                    unchanged_days=[],
                    reverified_item_ids=[
                        item.item_id for day in new_itinerary.days for item in day.items
                    ],
                    approval_required=True,
                    notes=[f"Updated {', '.join(patch.changes)} and regenerated your itinerary."],
                    intent=FeedbackIntent(
                        action=FeedbackAction.GENERIC,
                        target=FeedbackTarget.ITINERARY,
                        affected_task_ids=["transport", "accommodation", "experience"],
                        confidence=0.9,
                        raw_text=payload.message,
                    ),
                )
                if cache_key is not None:
                    store.put(cache_key, result)
                return result

    try:
        planning = planning_input_from_state(state)
        service = FeedbackService(
            replanner=Replanner(verifier=verifier),
            parser_llm=groq_llm(),
        )
        result = service.handle(
            itinerary=itinerary, planning=planning, message=payload.message
        )
    except (PlanningValidationError, ValueError) as exc:
        errors = getattr(exc, "errors", [str(exc)])
        raise HTTPException(status_code=422, detail={"errors": errors}) from None

    if result.itinerary is not None and result.changed_days:
        repository.save_itinerary(trip_id, result.itinerary)
    if cache_key is not None:
        store.put(cache_key, result)
    return result
