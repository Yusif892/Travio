"""Stable API and orchestration contracts owned by the intake layer."""
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .enums import ApprovalDecision, BookingStatus, IntakeStatus, TaskAgent, TaskStatus


class TripRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    origin: str | None = None
    destination: str | None = None
    departure_date: date | None = None
    return_date: date | None = None
    budget: Decimal | None = Field(default=None, gt=0)
    travelers: int | None = Field(default=None, gt=0)
    preferences: list[str] = Field(default_factory=list)
    currency: str = "USD"

    @field_validator("origin", "destination")
    @classmethod
    def strip_locations(cls, value: str | None) -> str | None:
        return value.strip() if value else None

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        text = (value or "").strip().upper()
        if len(text) != 3 or not text.isalpha():
            raise ValueError("currency must be a 3-letter ISO code")
        return text

    def missing_fields(self) -> list[str]:
        required = {
            "origin": self.origin,
            "destination": self.destination,
            "dates": self.departure_date and self.return_date,
            "budget": self.budget,
            "travelers": self.travelers,
        }
        return [name for name, value in required.items() if value is None or value is False]


class TripCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request: TripRequest = Field(default_factory=TripRequest)
    message: str = Field(default="", max_length=8000)
    user_id: str | None = Field(default=None, max_length=128)


class TripMessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(min_length=1, max_length=8000)
    request: TripRequest | None = None


class PlanningTask(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    agent: TaskAgent
    parameters: dict[str, Any] = Field(default_factory=dict)
    status: TaskStatus = TaskStatus.PENDING
    retry_count: int = Field(default=0, ge=0)
    failure_reason: str | None = None


class WorkflowError(BaseModel):
    code: str
    message: str
    task_id: str | None = None


class TripResponse(BaseModel):
    trip_id: UUID
    thread_id: str
    status: IntakeStatus
    message: str
    access_token: str | None = None
    missing_fields: list[str] = Field(default_factory=list)
    tasks: list[PlanningTask] = Field(default_factory=list)
    errors: list[WorkflowError] = Field(default_factory=list)


class TripRecord(BaseModel):
    trip_id: UUID = Field(default_factory=uuid4)
    thread_id: str = Field(default_factory=lambda: str(uuid4()))
    user_id: str | None = None
    status: str = "draft"
    trip_request: TripRequest = Field(default_factory=TripRequest)
    messages: list[dict[str, str]] = Field(default_factory=list)
    tasks: list[PlanningTask] = Field(default_factory=list)
    transport_options: list[dict[str, Any]] = Field(default_factory=list)
    lodging_options: list[dict[str, Any]] = Field(default_factory=list)
    experience_options: list[dict[str, Any]] = Field(default_factory=list)
    verification: dict[str, Any] | None = None
    itinerary: dict[str, Any] | None = None
    approval: dict[str, Any] | None = None
    bookings: list[dict[str, Any]] = Field(default_factory=list)
    errors: list[WorkflowError] = Field(default_factory=list)


class ApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: ApprovalDecision
    comment: str | None = Field(default=None, max_length=2000)
    expected_version: int | None = Field(default=None, ge=1)


class ApprovalRecord(BaseModel):
    trip_id: UUID
    user_id: str
    itinerary_version: int
    content_hash: str
    decision: ApprovalDecision
    comment: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class BookingRecord(BaseModel):
    booking_id: str
    trip_id: UUID
    user_id: str
    itinerary_version: int
    item_id: str
    item_kind: str
    status: BookingStatus
    confirmation_id: str | None = None
    provider: str = "mock"
    amount: Decimal | None = None
    currency: str = ""
    idempotency_key: str
    error: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class BookingResponse(BaseModel):
    trip_id: UUID
    itinerary_version: int
    status: BookingStatus
    partial: bool = False
    bookings: list[BookingRecord] = Field(default_factory=list)


class TripSummary(BaseModel):
    trip_id: UUID
    thread_id: str
    status: str = "draft"
    origin: str | None = None
    destination: str | None = None
    departure_date: date | None = None
    return_date: date | None = None


class TripDetail(BaseModel):
    trip_id: UUID
    thread_id: str
    status: str = "draft"
    trip_request: TripRequest
    tasks: list[PlanningTask] = Field(default_factory=list)
    errors: list[WorkflowError] = Field(default_factory=list)
    verification: dict[str, Any] | None = None
    itinerary: dict[str, Any] | None = None
    approval: dict[str, Any] | None = None
    bookings: list[dict[str, Any]] = Field(default_factory=list)


class PreferenceEntry(BaseModel):
    key: str = Field(min_length=1, max_length=128)
    value: Any
    category: str = Field(default="general", max_length=64)
    trip_id: UUID | None = None
    source: str = "user"


class PreferenceUpsertRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(min_length=1, max_length=128)
    value: Any
    category: str = Field(default="general", max_length=64)
    trip_id: UUID | None = None
