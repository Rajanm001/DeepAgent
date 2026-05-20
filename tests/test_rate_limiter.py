import asyncio

import pytest
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from api.middleware import InMemoryRateLimiter


def _build_app(max_per_minute: int, max_clients: int) -> Starlette:
    async def hello(_request):
        return PlainTextResponse("ok")

    app = Starlette(routes=[Route("/", hello)])
    app.add_middleware(InMemoryRateLimiter, max_per_minute=max_per_minute, max_clients=max_clients)
    return app


def test_rate_limit_blocks_after_threshold():
    app = _build_app(max_per_minute=2, max_clients=100)
    with TestClient(app) as client:
        assert client.get("/").status_code == 200
        assert client.get("/").status_code == 200
        r = client.get("/")
        assert r.status_code == 429
        assert r.json()["error"] == "rate_limited"


def test_max_clients_cap_evicts_oldest():
    # Build the middleware directly and exercise it without HTTP to control client IDs.
    async def runner():
        called = {"n": 0}

        async def app(_scope, _receive, _send):  # ASGI no-op
            called["n"] += 1

        middleware = InMemoryRateLimiter(app, max_per_minute=10, max_clients=3)

        class _Client:
            def __init__(self, host):
                self.host = host

        class _Req:
            def __init__(self, host):
                self.client = _Client(host)

        async def call_next(_request):
            class _Resp:
                status_code = 200
                headers: dict = {}

            return _Resp()

        for ip in ("1.1.1.1", "2.2.2.2", "3.3.3.3", "4.4.4.4"):
            await middleware.dispatch(_Req(ip), call_next)

        # cap=3, so the oldest IP must have been evicted
        assert len(middleware._window) == 3
        assert "1.1.1.1" not in middleware._window
        assert "4.4.4.4" in middleware._window

    asyncio.run(runner())


def test_invalid_max_clients_rejected():
    with pytest.raises(ValueError):
        InMemoryRateLimiter(app=lambda *a, **k: None, max_per_minute=10, max_clients=0)
