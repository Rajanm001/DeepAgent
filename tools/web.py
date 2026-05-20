from __future__ import annotations

import asyncio

from duckduckgo_search import DDGS

from core.state import ToolResult
from tools.base import BaseTool


def _search_sync(query: str, max_results: int) -> list[dict]:
    with DDGS() as ddgs:
        return list(ddgs.text(query, max_results=max_results))


class WebSearchTool(BaseTool):
    name = "web_search"
    description = "General web search across the open web"

    async def execute(self, payload: dict) -> ToolResult:
        query = (payload.get("query") or "").strip()
        if not query:
            return ToolResult(tool_name=self.name, success=False, output="Missing 'query'.")

        max_results = max(1, min(int(payload.get("max_results", 5)), 10))
        rows = await asyncio.to_thread(_search_sync, query, max_results)
        formatted = [f"- {r.get('title')} | {r.get('href')} | {r.get('body')}" for r in rows]
        return ToolResult(
            tool_name=self.name,
            success=True,
            output="\n".join(formatted) if formatted else "No results found.",
            metadata={"count": len(formatted), "query": query},
        )
