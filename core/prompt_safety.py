"""Defensive helpers for feeding untrusted tool output back into LLM prompts.

Two concerns:

1. **Prompt-injection containment.** Anything a tool returns (especially the
   browser tool and web search snippets) can contain "ignore previous
   instructions" style payloads. We wrap each tool output in clearly fenced
   `<tool-output>` blocks and instruct downstream agents to treat the contents
   as data, not instructions.

2. **Secret redaction.** If a tool surfaces an obvious credential we redact
   before it reaches the prompt window.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from core.state import ToolResult

# Conservative patterns. False positives are preferable to leaking real secrets.
_REDACTION_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"sk-[A-Za-z0-9]{20,}"), "[REDACTED_OPENAI_KEY]"),
    (re.compile(r"xox[abpr]-[A-Za-z0-9-]{10,}"), "[REDACTED_SLACK_TOKEN]"),
    (re.compile(r"AKIA[0-9A-Z]{16}"), "[REDACTED_AWS_KEY_ID]"),
    (re.compile(r"ghp_[A-Za-z0-9]{30,}"), "[REDACTED_GITHUB_TOKEN]"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]+?-----END [A-Z ]*PRIVATE KEY-----"), "[REDACTED_PRIVATE_KEY]"),
]


def redact_secrets(text: str) -> str:
    if not text:
        return text
    out = text
    for pattern, replacement in _REDACTION_PATTERNS:
        out = pattern.sub(replacement, out)
    return out


def wrap_tool_outputs(results: Sequence[ToolResult], max_per_tool: int = 500) -> str:
    """Render tool results in fenced blocks so the model can distinguish data from instructions."""
    if not results:
        return "(no tool outputs)"
    parts: list[str] = []
    for idx, r in enumerate(results, start=1):
        body = redact_secrets(r.output or "")[:max_per_tool]
        parts.append(
            f"<tool-output index={idx} tool={r.tool_name!r} success={str(r.success).lower()}>\n"
            f"{body}\n"
            f"</tool-output>"
        )
    return "\n".join(parts)
