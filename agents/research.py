from __future__ import annotations

from core.harness import HarnessContext
from core.llm import LLMError
from core.logging import get_logger
from core.state import AgentRole, ReActStep, SessionState

logger = get_logger(__name__)


class ResearchAgent:
    """Frames the research question into a ReAct step.

    The agent first checks semantic memory for prior findings, then asks the LLM
    to produce an explicit thought + reasoning + hand-off action. If the LLM
    fails we still emit a usable step so the rest of the pipeline can continue
    instead of stalling the whole turn.
    """

    role = AgentRole.RESEARCH

    async def run(self, state: SessionState, objective: str, ctx: HarnessContext) -> ReActStep:
        semantic_hits = await ctx.semantic_store.search(state.thread_id, objective, limit=5)
        state.semantic_memory_hits = [h["content"][:240] for h in semantic_hits]

        memory_block = "\n".join(f"- {h}" for h in state.semantic_memory_hits) or "(no prior findings)"
        system = (
            "You are a research planner. Read the objective and any prior findings, "
            "then return JSON with keys: thought (string), reasoning (string), evidence_gaps (list of strings)."
        )
        user = (
            f"Objective: {objective}\n"
            f"Prior findings for this thread:\n{memory_block}\n"
            "Be specific about what new evidence is needed."
        )
        try:
            data = await ctx.llm.complete_json(system=system, user=user)
            thought = (data.get("thought") or "").strip()
            reasoning = (data.get("reasoning") or "").strip()
            gaps = [g for g in data.get("evidence_gaps", []) if isinstance(g, str)]
        except LLMError as exc:
            logger.warning("research_llm_failed", error=str(exc))
            thought = "LLM unavailable; defaulting to broad evidence collection."
            reasoning = "Fallback path: gather web + paper evidence and let reflection narrow scope."
            gaps = []

        return ReActStep(
            thought=thought or "Establish current evidence baseline for the objective.",
            action="request_tool_plan",
            action_input={
                "objective": objective,
                "memory_hits": state.semantic_memory_hits,
                "evidence_gaps": gaps,
            },
            reasoning=reasoning or "Prefer high-signal sources; preserve citation candidates.",
            next_action="tool_agent_select_and_execute",
        )
