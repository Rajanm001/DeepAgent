from __future__ import annotations

from core.llm import LLMRouter
from core.state import ToolResult
from tools.base import BaseTool


class SummarizationTool(BaseTool):
    name = "summarization"
    description = "Condense long text or multi-source findings into high-signal summaries"

    def __init__(self, llm: LLMRouter):
        self._llm = llm

    async def execute(self, payload: dict) -> ToolResult:
        text = payload.get("text", "")
        style = payload.get("style", "executive")
        summary = await self._llm.complete(
            system="You are a concise research summarization engine.",
            user=(
                "Summarize the following text with key facts, caveats, and actionable implications. "
                f"Use style={style}.\n\n{text}"
            ),
        )
        return ToolResult(tool_name=self.name, success=True, output=summary)
