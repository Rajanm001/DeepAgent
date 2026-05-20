"""Async circuit breaker.

Three states:

- **closed**: calls pass through. Consecutive failures are counted.
- **open**: calls are short-circuited with `CircuitOpenError` for `cooldown_seconds`.
- **half_open**: a single probe call is allowed; success closes the breaker,
  failure re-opens it for another cooldown window.

Designed for the LLM router and any external dependency where a fast fail is
better than a long retry storm.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import TypeVar

T = TypeVar("T")


class CircuitOpenError(RuntimeError):
    """Raised when the breaker is open and the call is short-circuited."""


class AsyncCircuitBreaker:
    def __init__(self, *, failure_threshold: int = 5, cooldown_seconds: float = 30.0):
        if failure_threshold < 1:
            raise ValueError("failure_threshold must be >= 1")
        if cooldown_seconds <= 0:
            raise ValueError("cooldown_seconds must be > 0")
        self._failure_threshold = failure_threshold
        self._cooldown = cooldown_seconds
        self._failures = 0
        self._opened_at: float | None = None
        self._lock = asyncio.Lock()

    @property
    def state(self) -> str:
        if self._opened_at is None:
            return "closed"
        if (time.monotonic() - self._opened_at) >= self._cooldown:
            return "half_open"
        return "open"

    async def call(self, fn: Callable[[], Awaitable[T]]) -> T:
        if self.state == "open":
            raise CircuitOpenError("circuit is open; refusing call")
        try:
            result = await fn()
        except Exception:
            async with self._lock:
                self._failures += 1
                if self._failures >= self._failure_threshold:
                    self._opened_at = time.monotonic()
            raise
        # success: reset
        async with self._lock:
            self._failures = 0
            self._opened_at = None
        return result
