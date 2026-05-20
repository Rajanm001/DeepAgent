from __future__ import annotations

from abc import ABC, abstractmethod
from time import perf_counter
from typing import Any

from core.state import ToolResult


class BaseTool(ABC):
    name: str
    description: str

    @abstractmethod
    async def execute(self, payload: dict[str, Any]) -> ToolResult:
        raise NotImplementedError

    async def run(self, payload: dict[str, Any]) -> ToolResult:
        start = perf_counter()
        try:
            result = await self.execute(payload)
            result.duration_ms = int((perf_counter() - start) * 1000)
            return result
        except Exception as exc:  # noqa: BLE001
            return ToolResult(
                tool_name=self.name,
                success=False,
                output=f"{type(exc).__name__}: {exc}",
                duration_ms=int((perf_counter() - start) * 1000),
            )
