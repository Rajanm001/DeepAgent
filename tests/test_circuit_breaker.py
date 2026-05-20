import asyncio

import pytest

from core.circuit_breaker import AsyncCircuitBreaker, CircuitOpenError


@pytest.mark.asyncio
async def test_breaker_opens_after_threshold():
    breaker = AsyncCircuitBreaker(failure_threshold=3, cooldown_seconds=0.05)

    async def boom():
        raise RuntimeError("nope")

    for _ in range(3):
        with pytest.raises(RuntimeError):
            await breaker.call(boom)

    assert breaker.state == "open"

    with pytest.raises(CircuitOpenError):
        await breaker.call(boom)


@pytest.mark.asyncio
async def test_breaker_half_opens_then_closes_on_success():
    breaker = AsyncCircuitBreaker(failure_threshold=1, cooldown_seconds=0.02)

    async def boom():
        raise RuntimeError("nope")

    with pytest.raises(RuntimeError):
        await breaker.call(boom)
    assert breaker.state == "open"

    await asyncio.sleep(0.03)
    assert breaker.state == "half_open"

    async def ok():
        return 42

    result = await breaker.call(ok)
    assert result == 42
    assert breaker.state == "closed"


@pytest.mark.asyncio
async def test_breaker_reopens_on_half_open_failure():
    breaker = AsyncCircuitBreaker(failure_threshold=1, cooldown_seconds=0.02)

    async def boom():
        raise RuntimeError("nope")

    with pytest.raises(RuntimeError):
        await breaker.call(boom)
    await asyncio.sleep(0.03)
    assert breaker.state == "half_open"

    with pytest.raises(RuntimeError):
        await breaker.call(boom)
    assert breaker.state == "open"


def test_breaker_rejects_bad_config():
    with pytest.raises(ValueError):
        AsyncCircuitBreaker(failure_threshold=0, cooldown_seconds=1.0)
    with pytest.raises(ValueError):
        AsyncCircuitBreaker(failure_threshold=1, cooldown_seconds=0.0)
