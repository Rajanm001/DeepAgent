from __future__ import annotations

import time
import uuid
from collections import deque

import structlog
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

log = structlog.get_logger(__name__)


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Attach a correlation id and emit structured access logs per request."""

    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get("x-request-id") or f"req_{uuid.uuid4().hex}"
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request_id, path=request.url.path)

        start = time.perf_counter()
        try:
            response: Response = await call_next(request)
        except Exception as exc:  # noqa: BLE001
            log.exception("request_failed", error=str(exc))
            response = JSONResponse(
                {"error": "internal_error", "request_id": request_id},
                status_code=500,
            )

        duration_ms = int((time.perf_counter() - start) * 1000)
        response.headers["x-request-id"] = request_id
        log.info(
            "request_completed",
            method=request.method,
            status=response.status_code,
            duration_ms=duration_ms,
        )
        return response


class InMemoryRateLimiter(BaseHTTPMiddleware):
    """Per-IP sliding-window limiter.

    Single-node only — swap for Redis in HA. Memory growth is bounded two ways:

    - Idle clients (no requests in the last window) are evicted lazily on
      every dispatch.
    - A hard cap on the number of tracked clients prevents pathological
      growth under spoofed-IP floods; when the cap is hit the oldest bucket
      is evicted (FIFO via insertion order).
    """

    def __init__(self, app, max_per_minute: int, max_clients: int = 10000):
        super().__init__(app)
        if max_clients < 1:
            raise ValueError("max_clients must be >= 1")
        self._max = max_per_minute
        self._max_clients = max_clients
        # plain dict (not defaultdict) so we can control insertion order for FIFO eviction
        self._window: dict[str, deque[float]] = {}

    def _evict_idle(self, cutoff: float) -> None:
        # iterate over a snapshot since we mutate during iteration
        for client, bucket in list(self._window.items()):
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if not bucket:
                self._window.pop(client, None)

    async def dispatch(self, request: Request, call_next):
        client = request.client.host if request.client else "unknown"
        now = time.time()
        cutoff = now - 60.0

        self._evict_idle(cutoff)

        bucket = self._window.get(client)
        if bucket is None:
            if len(self._window) >= self._max_clients:
                # hard cap: drop the oldest entry to make room
                oldest = next(iter(self._window))
                self._window.pop(oldest, None)
            bucket = deque()
            self._window[client] = bucket

        if len(bucket) >= self._max:
            return JSONResponse(
                {"error": "rate_limited", "retry_after_seconds": 60},
                status_code=429,
            )
        bucket.append(now)
        return await call_next(request)
