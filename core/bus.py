from __future__ import annotations

from collections import deque
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field

from core.state import AgentRole


class AgentEnvelope(BaseModel):
    envelope_id: str = Field(default_factory=lambda: f"env_{uuid4().hex}")
    trace_id: str
    thread_id: str
    from_agent: AgentRole
    to_agent: AgentRole
    intent: str
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class AgentMessageBus:
    """In-process bounded message bus.

    Keeps a rolling window so long-lived runtimes don't grow unbounded.
    Callers typically read per-trace slices and persist them into SessionState.
    """

    def __init__(self, max_envelopes: int = 2048):
        self._messages: deque[AgentEnvelope] = deque(maxlen=max_envelopes)

    def publish(self, envelope: AgentEnvelope) -> None:
        self._messages.append(envelope)

    def by_trace(self, trace_id: str) -> list[AgentEnvelope]:
        return [m for m in self._messages if m.trace_id == trace_id]

    def all(self) -> list[AgentEnvelope]:
        return list(self._messages)
