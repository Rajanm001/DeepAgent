from __future__ import annotations

import asyncio

import arxiv

from core.state import ToolResult
from tools.base import BaseTool


def _search_sync(query: str, max_results: int) -> list[str]:
    search = arxiv.Search(
        query=query,
        max_results=max_results,
        sort_by=arxiv.SortCriterion.SubmittedDate,
    )
    items: list[str] = []
    for result in search.results():
        items.append(
            f"- {result.title} ({result.published.date()})\n"
            f"  authors: {', '.join(a.name for a in result.authors[:6])}\n"
            f"  url: {result.entry_id}\n"
            f"  summary: {result.summary[:500]}"
        )
    return items


class PaperSearchTool(BaseTool):
    name = "paper_search"
    description = "Search arXiv for recent academic papers"

    async def execute(self, payload: dict) -> ToolResult:
        query = (payload.get("query") or "").strip()
        if not query:
            return ToolResult(tool_name=self.name, success=False, output="Missing 'query'.")

        max_results = max(1, min(int(payload.get("max_results", 5)), 15))
        items = await asyncio.to_thread(_search_sync, query, max_results)
        return ToolResult(
            tool_name=self.name,
            success=True,
            output="\n".join(items) if items else "No papers found.",
            metadata={"count": len(items), "query": query},
        )
