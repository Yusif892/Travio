"""Provider contracts and the shared async gateway used by every agent.

Providers are plain objects with a synchronous ``search(query)`` method. The
gateway runs them off the event loop, applies a timeout and a small retry, and
returns a ``ProviderResult`` so agents can keep partial data instead of
crashing the graph.
"""
from __future__ import annotations

import asyncio
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol


class ProviderError(RuntimeError):
    """A provider failed after retries. ``partial_options`` may still be usable."""

    def __init__(self, message: str, partial_options: Sequence[dict[str, Any]] = ()) -> None:
        super().__init__(message)
        self.partial_options = list(partial_options)


class TransportProvider(Protocol):
    def search(self, query: dict[str, Any]) -> Sequence[dict[str, Any]]: ...


class AccommodationProvider(Protocol):
    def search(self, query: dict[str, Any]) -> Sequence[dict[str, Any]]: ...


class ExperienceProvider(Protocol):
    def search(self, query: dict[str, Any]) -> Sequence[dict[str, Any]]: ...


@dataclass
class ProviderResult:
    options: list[dict[str, Any]] = field(default_factory=list)
    partial: bool = False
    error: str | None = None


class RateLimiter:
    """Serialises provider calls and enforces a minimum interval between them."""

    def __init__(self, min_interval_seconds: float = 0.0) -> None:
        self._interval = max(float(min_interval_seconds), 0.0)
        self._lock = asyncio.Lock()
        self._next_allowed = 0.0

    async def wait(self) -> None:
        async with self._lock:
            now = time.monotonic()
            delay = self._next_allowed - now
            if delay > 0:
                await asyncio.sleep(delay)
                now = time.monotonic()
            self._next_allowed = now + self._interval


async def call_provider(
    provider: Any,
    query: dict[str, Any],
    *,
    timeout_s: float = 5.0,
    retries: int = 1,
    limiter: RateLimiter | None = None,
) -> ProviderResult:
    """Call ``provider.search`` with timeout, retry and partial-result capture."""

    if limiter is not None:
        await limiter.wait()

    last_error: Exception | None = None
    for _ in range(max(int(retries), 0) + 1):
        try:
            raw = await asyncio.wait_for(
                asyncio.to_thread(provider.search, query), timeout=timeout_s
            )
        except TimeoutError:
            last_error = ProviderError(f"provider timed out after {timeout_s}s")
        except ProviderError as exc:
            if exc.partial_options:
                return ProviderResult(options=list(exc.partial_options), partial=True, error=str(exc))
            last_error = exc
        except Exception as exc:  # noqa: BLE001 - provider errors are data
            last_error = ProviderError(str(exc))
        else:
            options = [dict(item) for item in raw]
            return ProviderResult(options=options)

    return ProviderResult(error=str(last_error or "provider failed"))
