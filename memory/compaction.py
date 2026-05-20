from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from datetime import datetime

from core.state import CompactedContext, SessionState
from memory.aging import prune_by_score


class ContextCompactor:
    """Summarize and age out session state once it grows past `trigger_turns`.

    Findings are ranked by a recency + goal-overlap score so the most relevant
    evidence stays in-context while older, off-topic results decay out.
    """

    def __init__(self, trigger_turns: int = 30, max_findings: int = 20):
        self.trigger_turns = trigger_turns
        self.max_findings = max_findings

    def should_compact(self, state: SessionState) -> bool:
        return len(state.messages) >= self.trigger_turns

    def compact(self, state: SessionState) -> CompactedContext:
        recent = state.messages[-self.trigger_turns :]
        goals = state.goals[-8:]
        entities = self._extract_entities(msg.content for msg in recent)

        findings_with_time: list[tuple[str, datetime | None]] = []
        for trace in state.traces[-8:]:
            for tool_result in trace.tool_results[-6:]:
                if tool_result.success:
                    findings_with_time.append(
                        (
                            f"{tool_result.tool_name}: {tool_result.output[:240]}",
                            tool_result.created_at,
                        )
                    )

        kept = prune_by_score(findings_with_time, goals, keep=self.max_findings)
        findings = [text for text, _ in kept]

        reasoning_history: list[str] = []
        decision_traces: list[str] = []
        for trace in state.traces[-10:]:
            for step in trace.steps[-6:]:
                if step.reasoning:
                    reasoning_history.append(step.reasoning[:240])
                if step.next_action:
                    decision_traces.append(step.next_action[:180])

        compacted = CompactedContext(
            goals=goals,
            entities=entities,
            important_findings=findings,
            reasoning_history=reasoning_history[-25:],
            decision_traces=decision_traces[-25:],
            compressed_turns=max(0, len(state.messages) - 12),
        )
        state.compacted_context = compacted
        if len(state.messages) > 12:
            state.messages = state.messages[-12:]
        return compacted

    @staticmethod
    def _extract_entities(texts: Iterable[str]) -> list[str]:
        tokens: list[str] = []
        for text in texts:
            tokens.extend(
                token.strip(".,:;()[]{}\"'").lower()
                for token in text.split()
                if len(token) > 4 and token[0].isalnum()
            )

        counter = Counter(tokens)
        return [word for word, _ in counter.most_common(25)]
