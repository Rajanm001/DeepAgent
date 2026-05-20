from __future__ import annotations

from core.state import ToolResult
from memory.semantic import SemanticMemoryStore
from tools.base import BaseTool


class MemorySearchTool(BaseTool):
    name = "memory_search"
    description = "Search thread-scoped semantic memory for prior findings"

    def __init__(self, semantic_store: SemanticMemoryStore):
        self._semantic_store = semantic_store

    async def execute(self, payload: dict) -> ToolResult:
        thread_id = payload["thread_id"]
        query = payload["query"]
        limit = int(payload.get("limit", 8))
        hits = await self._semantic_store.search(thread_id=thread_id, query=query, limit=limit)
        output = "\n".join(f"- ({h['kind']}) {h['content']}" for h in hits) if hits else "No memory hits"
        return ToolResult(
            tool_name=self.name,
            success=True,
            output=output,
            metadata={"count": len(hits)},
        )
