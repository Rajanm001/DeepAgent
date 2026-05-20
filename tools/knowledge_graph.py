from __future__ import annotations

import re

import networkx as nx

from core.state import ToolResult
from tools.base import BaseTool


class KnowledgeGraphTool(BaseTool):
    name = "knowledge_graph"
    description = "Extract light-weight entity graph from text findings"

    async def execute(self, payload: dict) -> ToolResult:
        text = payload.get("text", "")
        candidates = re.findall(r"\b[A-Z][a-zA-Z0-9-]{2,}\b", text)
        graph = nx.Graph()

        unique = list(dict.fromkeys(candidates))[:40]
        for node in unique:
            graph.add_node(node)

        for idx, src in enumerate(unique):
            for dst in unique[idx + 1 : idx + 5]:
                graph.add_edge(src, dst)

        edges = list(graph.edges())[:120]
        lines = [f"- {a} <-> {b}" for a, b in edges]
        return ToolResult(
            tool_name=self.name,
            success=True,
            output="\n".join(lines) if lines else "No graph edges extracted.",
            metadata={"nodes": graph.number_of_nodes(), "edges": graph.number_of_edges()},
        )
