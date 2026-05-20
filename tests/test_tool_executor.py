import asyncio

import pytest

from core.state import ToolResult
from core.tooling import ToolExecutor
from tools.base import BaseTool


class _Echo(BaseTool):
    name = "echo"
    description = "echo"

    async def execute(self, payload):
        return ToolResult(tool_name=self.name, success=True, output=str(payload.get("v", "")))


class _Boom(BaseTool):
    name = "boom"
    description = "always fails"

    async def execute(self, payload):
        raise RuntimeError("kaboom")


class _Slow(BaseTool):
    name = "slow"
    description = "takes too long"

    async def execute(self, payload):
        await asyncio.sleep(2)
        return ToolResult(tool_name=self.name, success=True, output="late")


@pytest.mark.asyncio
async def test_unknown_tool_returns_failed_result():
    ex = ToolExecutor(tools={}, max_parallel=2, timeout_seconds=1)
    result = await ex.execute("missing", {})
    assert result.success is False
    assert "not registered" in result.output.lower()


@pytest.mark.asyncio
async def test_exception_normalized_to_failed_result_via_base_run():
    ex = ToolExecutor(tools={"boom": _Boom()}, max_parallel=2, timeout_seconds=1)
    result = await ex.execute("boom", {})
    assert result.success is False
    assert "kaboom" in result.output


@pytest.mark.asyncio
async def test_parallel_collects_mixed_results():
    ex = ToolExecutor(tools={"echo": _Echo(), "boom": _Boom()}, max_parallel=4, timeout_seconds=1)
    results = await ex.execute_parallel(
        [
            {"tool_name": "echo", "payload": {"v": "a"}},
            {"tool_name": "boom", "payload": {}},
            {"tool_name": "echo", "payload": {"v": "b"}},
        ]
    )
    assert len(results) == 3
    assert results[0].success and results[0].output == "a"
    assert results[1].success is False
    assert results[2].success and results[2].output == "b"


@pytest.mark.asyncio
async def test_timeout_surfaces_as_failed_result():
    ex = ToolExecutor(tools={"slow": _Slow()}, max_parallel=2, timeout_seconds=0.1)
    # Retries on TimeoutError happen, but final raise is caught by execute_parallel's gather wrapper.
    results = await ex.execute_parallel([{"tool_name": "slow", "payload": {}}])
    assert results[0].success is False
