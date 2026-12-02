from fastapi import APIRouter

from app.api.endpoints import bookings, feedback, itinerary, preferences
from app.api.endpoints.trips import router as trips_router

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(trips_router)
api_router.include_router(itinerary.router)
api_router.include_router(feedback.router)
api_router.include_router(bookings.router)
api_router.include_router(preferences.router)
