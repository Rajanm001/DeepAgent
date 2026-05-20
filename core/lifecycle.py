"""Lifecycle events emitted by the runtime.

Consumers (metrics, tracing exporters, audit logs) register `EventHook`s and
receive a typed `RuntimeEvent` for every notable transition. The runtime never
awaits hook completion in a way that blocks the request — hooks that raise are
logged and swallowed so a broken exporter cannot kill the chat path.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum
from typing import Any

from core.logging import get_logger

logger = get_logger(__name__)


class EventKind(str, Enum):
    TURN_STARTED = "turn_started"
    AGENT_STARTED = "agent_started"
    AGENT_COMPLETED = "agent_completed"
    TOOL_DISPATCHED = "tool_dispatched"
    TOOL_FAILED = "tool_failed"
    COMPACTION = "compaction"
    CHECKPOINT_SAVED = "checkpoint_saved"
    TURN_COMPLETED = "turn_completed"
    TURN_FAILED = "turn_failed"


@dataclass(slots=True)
class RuntimeEvent:
    kind: EventKind
    thread_id: str
    trace_id: str | None = None
    payload: dict[str, Any] = field(default_factory=dict)
    at: datetime = field(default_factory=lambda: datetime.now(UTC))


EventHook = Callable[[RuntimeEvent], Awaitable[None]]


class EventBus:
    def __init__(self) -> None:
        self._hooks: list[EventHook] = []

    def subscribe(self, hook: EventHook) -> None:
        self._hooks.append(hook)

    async def emit(self, event: RuntimeEvent) -> None:
        if not self._hooks:
            return
        results = await asyncio.gather(
            *(self._safe(hook, event) for hook in self._hooks), return_exceptions=False
        )
        del results

    @staticmethod
    async def _safe(hook: EventHook, event: RuntimeEvent) -> None:
        try:
            await hook(event)
        except Exception as exc:  # noqa: BLE001 - hooks must never break the runtime
            logger.warning("event_hook_failed", error=str(exc), kind=event.kind.value)
