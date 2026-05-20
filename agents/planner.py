from __future__ import annotations

from core.harness import HarnessContext
from core.logging import get_logger
from core.state import AgentRole, AgentTask, SessionState

logger = get_logger(__name__)

_VALID_ASSIGNEES = {role.value for role in AgentRole}
_DEFAULT_ASSIGNEE = AgentRole.RESEARCH


class PlannerAgent:
    role = AgentRole.PLANNER

    async def run(self, state: SessionState, user_query: str, ctx: HarnessContext) -> list[AgentTask]:
        state.goals.append(user_query)
        prompt = (
            "You are a planner agent in a multi-agent research system. "
            "Return JSON with key 'tasks' as list of {title, objective, assignee}. "
            f"assignee must be one of: {sorted(_VALID_ASSIGNEES)}. "
            "Plan no more than 6 tasks. Prefer fewer high-quality tasks over many shallow ones."
        )
        data = await ctx.llm.complete_json(system=prompt, user=f"User objective: {user_query}")
        tasks: list[AgentTask] = []
        for item in data.get("tasks", []):
            assignee_raw = (item.get("assignee") or "").strip().lower()
            if assignee_raw not in _VALID_ASSIGNEES:
                logger.warning("planner_invalid_assignee", got=assignee_raw)
                assignee = _DEFAULT_ASSIGNEE
            else:
                assignee = AgentRole(assignee_raw)
            tasks.append(
                AgentTask(
                    title=(item.get("title") or "Untitled task")[:160],
                    objective=(item.get("objective") or "")[:600],
                    assignee=assignee,
                )
            )
        if not tasks:
            # Fall back to a single research task so the runtime can still make progress
            # even if the planner LLM returns an empty plan.
            tasks.append(
                AgentTask(title="Investigate user query", objective=user_query, assignee=_DEFAULT_ASSIGNEE)
            )
        state.tasks.extend(tasks)
        return tasks
