from __future__ import annotations

import re

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from core.state import ToolResult
from tools.base import BaseTool

_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|alter|truncate|grant|revoke|create|merge|"
    r"vacuum|reindex|copy|comment|attach|detach|call|do)\b",
    re.IGNORECASE,
)


class SQLTool(BaseTool):
    name = "sql"
    description = "Run a single read-only SELECT/WITH query against the analytics database"

    def __init__(self, dsn: str, row_limit: int = 100, statement_timeout_ms: int = 5000):
        self._engine = create_async_engine(dsn, future=True, pool_pre_ping=True)
        self._row_limit = row_limit
        self._statement_timeout_ms = statement_timeout_ms

    async def dispose(self) -> None:
        await self._engine.dispose()

    def _validate(self, query: str) -> str | None:
        stripped = query.strip().rstrip(";").strip()
        if not stripped:
            return "Empty query."
        if ";" in stripped:
            return "Multiple statements are not allowed."
        head = stripped.split(None, 1)[0].lower()
        if head not in {"select", "with"}:
            return "Only SELECT or WITH queries are permitted."
        if _FORBIDDEN.search(stripped):
            return "Query contains forbidden keywords."
        return None

    async def execute(self, payload: dict) -> ToolResult:
        query = payload.get("query", "")
        problem = self._validate(query)
        if problem:
            return ToolResult(tool_name=self.name, success=False, output=problem)

        # SET LOCAL only applies inside a transaction; the explicit block is required
        # to make the statement_timeout actually bind to the SELECT.
        async with self._engine.connect() as conn, conn.begin():
            await conn.execute(text(f"SET LOCAL statement_timeout = {self._statement_timeout_ms}"))
            result = await conn.execute(text(query))
            rows = result.mappings().all()

        truncated = rows[: self._row_limit]
        output = "\n".join(str(dict(r)) for r in truncated) if truncated else "No rows."
        return ToolResult(
            tool_name=self.name,
            success=True,
            output=output,
            metadata={"rows": len(truncated), "truncated": len(rows) > self._row_limit},
        )
