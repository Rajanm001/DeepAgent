from __future__ import annotations

import asyncio

from agents.critic import CriticAgent
from agents.planner import PlannerAgent
from agents.reflection import ReflectionAgent
from agents.research import ResearchAgent
from agents.synthesizer import SynthesizerAgent
from agents.tool_agent import ToolAgent
from core.bus import AgentEnvelope, AgentMessageBus
from core.harness import HarnessContext
from core.lifecycle import EventKind, RuntimeEvent
from core.logging import get_logger
from core.state import AgentRole, ExecutionTrace, SessionState

logger = get_logger(__name__)


class TurnTimeoutError(RuntimeError):
    """Raised when a single turn exceeds the configured timeout."""


class DeepResearchRuntime:
    """Coordinates the six agents for a single conversational turn.

    Each turn:

    1. Planner shapes the user query into tasks.
    2. Research drafts a ReAct step with prior-memory context.
    3. Tool agent picks tools and executes them in parallel.
    4. Reflection critiques the observations.
    5. Critic scores confidence in a single JSON call.
    6. Synthesizer produces the final answer.

    The runtime emits :class:`RuntimeEvent` notifications for every transition,
    wraps the whole turn in ``asyncio.wait_for`` so a wedged provider cannot
    starve a request indefinitely, and records failed tool calls in a
    per-thread dead-letter queue for later inspection.
    """

    def __init__(self, ctx: HarnessContext):
        self._ctx = ctx
        self._bus = AgentMessageBus()
        self._planner = PlannerAgent()
        self._research = ResearchAgent()
        self._tool_agent = ToolAgent()
        self._reflection = ReflectionAgent()
        self._critic = CriticAgent()
        self._synthesizer = SynthesizerAgent()

    async def run_turn(self, state: SessionState, user_query: str) -> tuple[SessionState, str]:
        try:
            return await asyncio.wait_for(
                self._run_turn_inner(state, user_query),
                timeout=self._ctx.turn_timeout_seconds,
            )
        except TimeoutError as exc:
            await self._ctx.events.emit(
                RuntimeEvent(
                    kind=EventKind.TURN_FAILED,
                    thread_id=state.thread_id,
                    payload={"reason": "timeout", "timeout_seconds": self._ctx.turn_timeout_seconds},
                )
            )
            logger.error(
                "runtime_turn_timeout",
                thread_id=state.thread_id,
                timeout_seconds=self._ctx.turn_timeout_seconds,
            )
            raise TurnTimeoutError(
                f"Turn exceeded {self._ctx.turn_timeout_seconds}s"
            ) from exc

    async def _emit(self, kind: EventKind, *, state: SessionState, trace_id: str | None, **payload) -> None:
        await self._ctx.events.emit(
            RuntimeEvent(kind=kind, thread_id=state.thread_id, trace_id=trace_id, payload=payload)
        )

    async def _run_turn_inner(self, state: SessionState, user_query: str) -> tuple[SessionState, str]:
        state.append_message("user", user_query)
        trace = ExecutionTrace(thread_id=state.thread_id)

        await self._emit(EventKind.TURN_STARTED, state=state, trace_id=trace.trace_id, user_query_chars=len(user_query))

        # 1) Plan
        await self._emit(EventKind.AGENT_STARTED, state=state, trace_id=trace.trace_id, agent="planner")
        tasks = await self._planner.run(state=state, user_query=user_query, ctx=self._ctx)
        objective = tasks[0].objective if tasks else user_query
        await self._emit(EventKind.AGENT_COMPLETED, state=state, trace_id=trace.trace_id, agent="planner", tasks=len(tasks))
        self._bus.publish(
            AgentEnvelope(
                trace_id=trace.trace_id,
                thread_id=state.thread_id,
                from_agent=AgentRole.PLANNER,
                to_agent=AgentRole.RESEARCH,
                intent="dispatch_primary_objective",
                payload={"objective": objective},
            )
        )

        # 2) Research
        await self._emit(EventKind.AGENT_STARTED, state=state, trace_id=trace.trace_id, agent="research")
        react_step = await self._research.run(state=state, objective=objective, ctx=self._ctx)
        trace.steps.append(react_step)
        await self._emit(EventKind.AGENT_COMPLETED, state=state, trace_id=trace.trace_id, agent="research")
        self._bus.publish(
            AgentEnvelope(
                trace_id=trace.trace_id,
                thread_id=state.thread_id,
                from_agent=AgentRole.RESEARCH,
                to_agent=AgentRole.TOOL,
                intent="request_tool_execution",
                payload=react_step.action_input,
            )
        )

        # 3) Tools
        await self._emit(EventKind.AGENT_STARTED, state=state, trace_id=trace.trace_id, agent="tool")
        acted_step, tool_results = await self._tool_agent.run(step=react_step, ctx=self._ctx)
        trace.steps.append(acted_step)
        trace.tool_results.extend(tool_results)
        await self._emit(
            EventKind.TOOL_DISPATCHED,
            state=state,
            trace_id=trace.trace_id,
            count=len(tool_results),
            tools=[r.tool_name for r in tool_results],
        )

        # Dead-letter queue for failed tool calls so callers can audit failures.
        dlq = state.execution_memory.setdefault("dlq", [])
        for r in tool_results:
            if not r.success:
                dlq.append(
                    {
                        "trace_id": trace.trace_id,
                        "tool_name": r.tool_name,
                        "output": r.output[:500],
                        "at": r.created_at.isoformat(),
                    }
                )
                await self._emit(
                    EventKind.TOOL_FAILED,
                    state=state,
                    trace_id=trace.trace_id,
                    tool_name=r.tool_name,
                    output=r.output[:240],
                )
        if len(dlq) > 200:
            del dlq[:-200]
        await self._emit(EventKind.AGENT_COMPLETED, state=state, trace_id=trace.trace_id, agent="tool")

        # 4) Reflection
        await self._emit(EventKind.AGENT_STARTED, state=state, trace_id=trace.trace_id, agent="reflection")
        reflection = await self._reflection.run(
            objective=objective,
            step=acted_step,
            results=tool_results,
            ctx=self._ctx,
        )
        trace.reflection_notes.append(reflection)
        await self._emit(EventKind.AGENT_COMPLETED, state=state, trace_id=trace.trace_id, agent="reflection")
        self._bus.publish(
            AgentEnvelope(
                trace_id=trace.trace_id,
                thread_id=state.thread_id,
                from_agent=AgentRole.TOOL,
                to_agent=AgentRole.REFLECTION,
                intent="request_self_check",
                payload={"tool_count": len(tool_results)},
            )
        )

        # 5) Critic
        await self._emit(EventKind.AGENT_STARTED, state=state, trace_id=trace.trace_id, agent="critic")
        critique, confidence = await self._critic.run(
            objective=objective,
            reflection=reflection,
            results=tool_results,
            ctx=self._ctx,
        )
        trace.critic_notes.append(critique)
        trace.confidence = confidence
        await self._emit(
            EventKind.AGENT_COMPLETED, state=state, trace_id=trace.trace_id, agent="critic", confidence=confidence
        )
        self._bus.publish(
            AgentEnvelope(
                trace_id=trace.trace_id,
                thread_id=state.thread_id,
                from_agent=AgentRole.REFLECTION,
                to_agent=AgentRole.CRITIC,
                intent="request_confidence_validation",
                payload={"reflection": reflection[:400]},
            )
        )

        # 6) Synthesis
        await self._emit(EventKind.AGENT_STARTED, state=state, trace_id=trace.trace_id, agent="synthesizer")
        final_answer = await self._synthesizer.run(
            objective=objective,
            tool_results=tool_results,
            reflection=reflection,
            critique=critique,
            confidence=confidence,
            ctx=self._ctx,
        )
        await self._emit(EventKind.AGENT_COMPLETED, state=state, trace_id=trace.trace_id, agent="synthesizer")
        self._bus.publish(
            AgentEnvelope(
                trace_id=trace.trace_id,
                thread_id=state.thread_id,
                from_agent=AgentRole.CRITIC,
                to_agent=AgentRole.SYNTHESIZER,
                intent="request_final_synthesis",
                payload={"confidence": confidence},
            )
        )

        state.append_message("assistant", final_answer)
        state.add_trace(trace)
        state.execution_memory[trace.trace_id] = {
            "envelopes": [env.model_dump(mode="json") for env in self._bus.by_trace(trace.trace_id)]
        }

        # Persist successful tool outputs into semantic memory.
        for result in tool_results:
            if result.success and result.output:
                await self._ctx.semantic_store.put(
                    thread_id=state.thread_id,
                    content=f"[{result.tool_name}] {result.output[:1200]}",
                    kind="tool_output",
                )

        if self._ctx.compactor.should_compact(state):
            compacted = self._ctx.compactor.compact(state)
            summary = (
                f"Compacted {compacted.compressed_turns} turns; "
                f"goals={len(compacted.goals)} entities={len(compacted.entities)}"
            )
            state.add_short_memory(summary)
            await self._emit(
                EventKind.COMPACTION,
                state=state,
                trace_id=trace.trace_id,
                compressed_turns=compacted.compressed_turns,
            )

        checkpoint_summary = self._make_checkpoint_summary(state, objective, confidence)
        await self._ctx.checkpoint_store.save(state, summary=checkpoint_summary)
        await self._emit(
            EventKind.CHECKPOINT_SAVED, state=state, trace_id=trace.trace_id, summary=checkpoint_summary[:120]
        )

        await self._emit(
            EventKind.TURN_COMPLETED,
            state=state,
            trace_id=trace.trace_id,
            confidence=confidence,
            tools=[r.tool_name for r in tool_results],
        )

        logger.info(
            "runtime_turn_completed",
            thread_id=state.thread_id,
            trace_id=trace.trace_id,
            confidence=confidence,
            tools=[r.tool_name for r in tool_results],
        )

        return state, final_answer

    @staticmethod
    def _make_checkpoint_summary(state: SessionState, objective: str, confidence: float) -> str:
        goals = "; ".join(state.goals[-3:])
        return f"objective={objective[:160]} | confidence={confidence:.2f} | goals={goals[:220]}"
