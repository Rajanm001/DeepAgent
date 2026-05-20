from __future__ import annotations

from core.harness import HarnessContext
from core.llm import LLMError
from core.logging import get_logger
from core.prompt_safety import wrap_tool_outputs
from core.state import AgentRole, ReActStep, ToolResult

logger = get_logger(__name__)


class ToolAgent:
    role = AgentRole.TOOL

    async def decide_tools(
        self,
        objective: str,
        memory_hits: list[str],
        available_tools: list[str],
        ctx: HarnessContext,
    ) -> list[dict]:
        system = (
            "You are a tool-selection agent. Return JSON with key 'calls': "
            "a list of {tool_name, payload}. Select tools dynamically; avoid unnecessary calls; "
            "prefer memory_search first when prior findings look relevant. "
            "Calls in the list will be executed in parallel, so do not order-couple them."
        )
        user = (
            f"Objective: {objective}\n"
            f"Memory hits: {memory_hits}\n"
            f"Available tools: {available_tools}\n"
            "Prefer multiple tools if uncertainty is high; prefer fewer when memory already covers it."
        )
        try:
            data = await ctx.llm.complete_json(system=system, user=user)
        except LLMError as exc:
            logger.warning("tool_agent_llm_failed", error=str(exc))
            return []

        calls: list[dict] = []
        for call in data.get("calls", []):
            name = call.get("tool_name")
            if name in available_tools and isinstance(call.get("payload", {}), dict):
                calls.append({"tool_name": name, "payload": call.get("payload", {})})
        return calls

    async def execute_calls(self, calls: list[dict], ctx: HarnessContext) -> list[ToolResult]:
        if not calls:
            return []
        return await ctx.tool_executor.execute_parallel(calls)

    async def run(self, step: ReActStep, ctx: HarnessContext) -> tuple[ReActStep, list[ToolResult]]:
        calls = await self.decide_tools(
            objective=step.action_input.get("objective", ""),
            memory_hits=step.action_input.get("memory_hits", []),
            available_tools=ctx.tool_executor.names,
            ctx=ctx,
        )
        results = await self.execute_calls(calls, ctx)
        observation = wrap_tool_outputs(results, max_per_tool=500) if results else "(no tool calls made)"
        updated = ReActStep(
            thought=step.thought,
            action="parallel_tool_execution",
            action_input={"calls": calls},
            observation=observation,
            reasoning="Tool outputs captured for reflection and critique.",
            next_action="reflection_agent_review",
        )
        return updated, results
