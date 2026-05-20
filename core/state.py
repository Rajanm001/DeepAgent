from __future__ import annotations

from datetime import UTC, datetime
from enum import Enum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field


class AgentRole(str, Enum):
    PLANNER = "planner"
    RESEARCH = "research"
    TOOL = "tool"
    REFLECTION = "reflection"
    CRITIC = "critic"
    SYNTHESIZER = "synthesizer"


class Message(BaseModel):
    role: str
    content: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ReActStep(BaseModel):
    thought: str
    action: str | None = None
    action_input: dict[str, Any] = Field(default_factory=dict)
    observation: str | None = None
    reasoning: str | None = None
    next_action: str | None = None


class ToolResult(BaseModel):
    tool_name: str
    success: bool
    output: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    duration_ms: int = 0
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ExecutionTrace(BaseModel):
    trace_id: str = Field(default_factory=lambda: f"trc_{uuid4().hex}")
    thread_id: str
    steps: list[ReActStep] = Field(default_factory=list)
    tool_results: list[ToolResult] = Field(default_factory=list)
    reflection_notes: list[str] = Field(default_factory=list)
    critic_notes: list[str] = Field(default_factory=list)
    confidence: float = 0.0


class AgentTask(BaseModel):
    task_id: str = Field(default_factory=lambda: f"tsk_{uuid4().hex}")
    title: str
    objective: str
    assignee: AgentRole
    dependencies: list[str] = Field(default_factory=list)
    completed: bool = False


class CompactedContext(BaseModel):
    goals: list[str] = Field(default_factory=list)
    entities: list[str] = Field(default_factory=list)
    important_findings: list[str] = Field(default_factory=list)
    reasoning_history: list[str] = Field(default_factory=list)
    decision_traces: list[str] = Field(default_factory=list)
    compressed_turns: int = 0


class SessionState(BaseModel):
    thread_id: str = Field(default_factory=lambda: f"thr_{uuid4().hex}")
    user_id: str = "anonymous"
    session_id: str = Field(default_factory=lambda: f"ses_{uuid4().hex}")
    goals: list[str] = Field(default_factory=list)
    messages: list[Message] = Field(default_factory=list)
    tasks: list[AgentTask] = Field(default_factory=list)
    traces: list[ExecutionTrace] = Field(default_factory=list)
    short_term_memory: list[str] = Field(default_factory=list)
    long_term_memory_keys: list[str] = Field(default_factory=list)
    semantic_memory_hits: list[str] = Field(default_factory=list)
    execution_memory: dict[str, Any] = Field(default_factory=dict)
    compacted_context: CompactedContext = Field(default_factory=CompactedContext)
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    def append_message(self, role: str, content: str) -> None:
        self.messages.append(Message(role=role, content=content))
        self.updated_at = datetime.now(UTC)

    def add_trace(self, trace: ExecutionTrace) -> None:
        self.traces.append(trace)
        self.updated_at = datetime.now(UTC)

    def add_short_memory(self, entry: str) -> None:
        self.short_term_memory.append(entry)
        if len(self.short_term_memory) > 200:
            self.short_term_memory = self.short_term_memory[-200:]
        self.updated_at = datetime.now(UTC)
