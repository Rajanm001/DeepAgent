from __future__ import annotations

from dataclasses import dataclass, field

from core.lifecycle import EventBus
from core.llm import LLMRouter
from core.tooling import ToolExecutor
from memory.checkpoint import CheckpointStore
from memory.compaction import ContextCompactor
from memory.semantic import SemanticMemoryStore


@dataclass(slots=True)
class HarnessContext:
    llm: LLMRouter
    tool_executor: ToolExecutor
    checkpoint_store: CheckpointStore
    semantic_store: SemanticMemoryStore
    compactor: ContextCompactor
    turn_timeout_seconds: float = 180.0
    events: EventBus = field(default_factory=EventBus)
