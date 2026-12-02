"""Provider registry.

The defaults are deterministic mocks so the application works offline. Replace
these instances with real adapters without changing the agents.
"""
from __future__ import annotations

from app.providers.base import RateLimiter
from app.providers.mocks.accommodation import MockAccommodationProvider
from app.providers.mocks.experiences import MockExperienceProvider
from app.providers.mocks.transport import MockTransportProvider

transport_provider = MockTransportProvider()
accommodation_provider = MockAccommodationProvider()
experience_provider = MockExperienceProvider()

transport_limiter = RateLimiter(min_interval_seconds=0.05)
accommodation_limiter = RateLimiter(min_interval_seconds=0.05)
experience_limiter = RateLimiter(min_interval_seconds=0.05)

__all__ = [
    "accommodation_limiter",
    "accommodation_provider",
    "experience_limiter",
    "experience_provider",
    "transport_limiter",
    "transport_provider",
]
