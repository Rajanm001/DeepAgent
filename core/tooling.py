from __future__ import annotations

import asyncio
from typing import Any

from tenacity import AsyncRetrying, retry_if_exception_type, stop_after_attempt, wait_exponential

from core.logging import get_logger
from core.state import ToolResult
from tools.base import BaseTool

logger = get_logger(__name__)


class ToolExecutor:
    def __init__(self, tools: dict[str, BaseTool], max_parallel: int = 4, timeout_seconds: int = 25):
        self._tools = tools
        self._sem = asyncio.Semaphore(max_parallel)
        self._timeout_seconds = timeout_seconds

    async def execute(self, tool_name: str, payload: dict[str, Any]) -> ToolResult:
        tool = self._tools.get(tool_name)
        if tool is None:
            return ToolResult(tool_name=tool_name, success=False, output="Tool is not registered.")

        async with self._sem:
            async for attempt in AsyncRetrying(
                wait=wait_exponential(multiplier=0.5, min=0.5, max=4),
                stop=stop_after_attempt(3),
                retry=retry_if_exception_type((TimeoutError, ConnectionError)),
                reraise=True,
            ):
                with attempt:
                    try:
                        return await asyncio.wait_for(tool.run(payload), timeout=self._timeout_seconds)
                    except TimeoutError as exc:
                        raise TimeoutError(f"Timeout in tool {tool_name}") from exc

    async def execute_parallel(self, calls: list[dict[str, Any]]) -> list[ToolResult]:
        coros = [self.execute(c["tool_name"], c.get("payload", {})) for c in calls]
        results = await asyncio.gather(*coros, return_exceptions=True)
        normalized: list[ToolResult] = []
        for item, call in zip(results, calls, strict=False):
            if isinstance(item, Exception):
                logger.error("tool_parallel_error", tool_name=call["tool_name"], error=str(item))
                normalized.append(ToolResult(tool_name=call["tool_name"], success=False, output=str(item)))
            else:
                normalized.append(item)
        return normalized

    @property
    def names(self) -> list[str]:
        return list(self._tools.keys())
