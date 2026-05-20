from __future__ import annotations

import re

import numexpr as ne

from core.state import ToolResult
from tools.base import BaseTool

_MAX_EXPRESSION_LENGTH = 256
# Allow digits, the four arithmetic operators, parentheses, decimal point,
# comma, whitespace, percent, and scientific-notation 'e'/'E'. Everything else
# is rejected before it reaches numexpr, including identifiers, attribute
# access, and the assignment operator.
_ALLOWED_CHARS = re.compile(r"^[0-9+\-*/().,\s%eE]+$")


class CalculatorTool(BaseTool):
    name = "calculator"
    description = "Evaluate a numeric expression (numexpr). No assignments or arbitrary function calls."

    async def execute(self, payload: dict) -> ToolResult:
        expression = (payload.get("expression") or "").strip()
        if not expression:
            return ToolResult(tool_name=self.name, success=False, output="Missing 'expression'.")
        if len(expression) > _MAX_EXPRESSION_LENGTH:
            return ToolResult(tool_name=self.name, success=False, output="Expression too long.")
        if not _ALLOWED_CHARS.match(expression):
            return ToolResult(
                tool_name=self.name,
                success=False,
                output="Expression contains disallowed characters.",
            )

        try:
            value = ne.evaluate(expression).item()
        except (SyntaxError, ValueError, KeyError, TypeError, ZeroDivisionError) as exc:
            return ToolResult(
                tool_name=self.name,
                success=False,
                output=f"Could not evaluate expression: {exc}",
            )
        return ToolResult(
            tool_name=self.name,
            success=True,
            output=str(value),
            metadata={"expression": expression},
        )
