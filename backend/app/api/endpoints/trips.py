from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, status

from app.api.deps import (
    TripRepository,
    get_approval_store,
    get_booking_store,
    get_trip_repository,
    get_trip_store,
)
from app.api.security import get_current_user
from app.domain.enums import IntakeStatus
from app.domain.schemas import (
    TripCreateRequest,
    TripDetail,
    TripMessageRequest,
    TripRecord,
    TripRequest,
    TripResponse,
    TripSummary,
    WorkflowError,
)
from app.graph.workflow import run_planning_graph
from app.planner.models import Itinerary
from app.services.guardrails import evaluate_intake
from app.services.orchestration import planning_orchestrator

router = APIRouter(prefix="/trips", tags=["trips"])

CurrentUser = Annotated[str | None, Depends(get_current_user)]
TripStore = Annotated[Any, Depends(get_trip_store)]
TripRepositoryDep = Annotated[TripRepository, Depends(get_trip_repository)]
ApprovalStore = Annotated[Any, Depends(get_approval_store)]
BookingStore = Annotated[Any, Depends(get_booking_store)]


def _merge_request(existing: TripRequest, update: TripRequest) -> TripRequest:
    """Only overwrite a value when the user supplied a new non-null value."""
    return TripRequest(**{name: getattr(update, name) if name in update.model_fields_set and getattr(update, name) is not None else getattr(existing, name)
                          for name in TripRequest.model_fields})


def _response(record: TripRecord, decision) -> TripResponse:
    return TripResponse(trip_id=record.trip_id, thread_id=record.thread_id, status=decision.status,
                        message=decision.message, missing_fields=decision.missing_fields,
                        tasks=record.tasks, errors=record.errors)


def _persist_after_planning(record: TripRecord, repository: TripRepository) -> None:
    if record.itinerary:
        try:
            itinerary = Itinerary.model_validate(record.itinerary)
            repository.save_itinerary(str(record.trip_id), itinerary)
            record.status = "awaiting_approval"
        except Exception as exc:  # noqa: BLE001 - persistence errors become state
            record.errors.append(
                WorkflowError(code="itinerary_persist_failed", message=str(exc))
            )
    elif record.tasks:
        record.status = "planning"


@router.post("", response_model=TripResponse, status_code=status.HTTP_201_CREATED)
async def create_trip(
    payload: TripCreateRequest,
    store: TripStore,
    repository: TripRepositoryDep,
) -> TripResponse:
    record = TripRecord(user_id=payload.user_id, trip_request=payload.request)
    if payload.message:
        record.messages.append({"role": "user", "content": payload.message})
    decision = evaluate_intake(record.trip_request, payload.message)

    # Create before planning so a PostgreSQL repository can reference the trip
    # row when it stores the first itinerary version.
    store.create(record)
    if decision.status is IntakeStatus.ACCEPTED:
        await run_planning_graph(record, planning_orchestrator)
        _persist_after_planning(record, repository)
        store.save(record)
    return _response(record, decision)


@router.get("", response_model=list[TripSummary])
def list_trips(user: CurrentUser, store: TripStore) -> list[TripSummary]:
    rows = store.list_trips(user)
    return [TripSummary.model_validate(row) for row in rows]


@router.get("/{trip_id}", response_model=TripDetail)
def get_trip(
    trip_id: UUID,
    user: CurrentUser,
    store: TripStore,
    approvals: ApprovalStore,
    bookings: BookingStore,
) -> TripDetail:
    record = store.get(trip_id, user)
    if record is None:
        raise HTTPException(status_code=404, detail="Trip not found")
    if record.user_id and record.user_id != user:
        raise HTTPException(status_code=404, detail="Trip not found")
    approval = record.approval
    if approval is None:
        latest = approvals.latest(trip_id)
        approval = latest.model_dump(mode="json") if latest is not None else None
    booking_rows = record.bookings or [
        booking.model_dump(mode="json") for booking in bookings.list(trip_id)
    ]
    return TripDetail(
        trip_id=record.trip_id,
        thread_id=record.thread_id,
        status=record.status,
        trip_request=record.trip_request,
        tasks=record.tasks,
        errors=record.errors,
        verification=record.verification,
        itinerary=record.itinerary,
        approval=approval,
        bookings=booking_rows,
    )


@router.post("/{trip_id}/messages", response_model=TripResponse)
async def continue_trip(
    trip_id: UUID,
    payload: TripMessageRequest,
    store: TripStore,
    repository: TripRepositoryDep,
    x_user_id: Annotated[str | None, Header()] = None,
) -> TripResponse:
    record = store.get(trip_id, x_user_id)
    if not record:
        raise HTTPException(status_code=404, detail="Trip not found")
    record.messages.append({"role": "user", "content": payload.message})
    if payload.request is not None:
        record.trip_request = _merge_request(record.trip_request, payload.request)
    # The API accepts an optional structured patch alongside conversational
    # text; fields omitted from that patch never erase prior valid answers.
    decision = evaluate_intake(record.trip_request, payload.message)

    if decision.status is IntakeStatus.ACCEPTED:
        # Retry failures directly; otherwise map explicit feedback to only the
        # named planning domain so successful unrelated results remain intact.
        if any(task.status.value == "failed" for task in record.tasks):
            await planning_orchestrator.run(record, retry_only=True)
        elif record.tasks:
            await planning_orchestrator.rerun_changed_domains(record, payload.message)
        _persist_after_planning(record, repository)

    store.save(record)
    return _response(record, decision)
