from enum import Enum


class TaskAgent(str, Enum):
    TRANSPORTATION = "transportation"
    ACCOMMODATION = "accommodation"
    EXPERIENCES = "experiences"


class TaskStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"


class IntakeStatus(str, Enum):
    CLARIFICATION_NEEDED = "clarification_needed"
    REJECTED = "rejected"
    ACCEPTED = "accepted"


class ApprovalDecision(str, Enum):
    APPROVED = "approved"
    REJECTED = "rejected"


class BookingStatus(str, Enum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    FAILED = "failed"
    PARTIALLY_BOOKED = "partially_booked"
