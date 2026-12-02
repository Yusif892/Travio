from uuid import UUID

from app.domain.schemas import TripRecord


class InMemoryTripStore:
    """A replaceable repository used until the persistence owner adds PostgreSQL."""
    def __init__(self) -> None:
        self._records: dict[UUID, TripRecord] = {}

    def create(self, record: TripRecord) -> TripRecord:
        self._records[record.trip_id] = record
        return record

    def get(self, trip_id: UUID, user_id: str | None = None) -> TripRecord | None:
        record = self._records.get(trip_id)
        if record and (not user_id or not record.user_id or record.user_id != user_id):
            return None
        return record

    def save(self, record: TripRecord) -> TripRecord:
        self._records[record.trip_id] = record
        return record

    def list_trips(self, user_id: str | None = None, limit: int = 50, offset: int = 0) -> list[dict]:
        if not user_id:
            return []
        records = sorted(self._records.values(), key=lambda item: str(item.trip_id), reverse=True)
        records = [item for item in records if item.user_id == user_id]
        window = records[max(0, offset): max(0, offset) + max(1, min(limit, 200))]
        return [
            {
                "trip_id": record.trip_id,
                "thread_id": record.thread_id,
                "status": record.status,
                "origin": record.trip_request.origin,
                "destination": record.trip_request.destination,
                "departure_date": record.trip_request.departure_date,
                "return_date": record.trip_request.return_date,
            }
            for record in window
        ]


trip_store = InMemoryTripStore()
