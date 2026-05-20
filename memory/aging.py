"""Memory aging and relevance ranking for the context compactor.

Two responsibilities:

- **Aging / decay**: older findings get a multiplicative penalty so the same
  fact reasserted recently outranks a year-old observation.
- **Relevance scoring**: a lexical overlap score against the current goals plus
  the recency bonus produces a single number we can sort by.

This is deliberately small. Real semantic relevance lives in Weaviate; aging is
about keeping the *in-context* surface small without losing the things the user
keeps coming back to.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable
from datetime import UTC, datetime

_WORD = re.compile(r"[A-Za-z0-9_]{3,}")


def _tokens(text: str) -> set[str]:
    return {m.group(0).lower() for m in _WORD.finditer(text)}


def lexical_overlap(text: str, goals: Iterable[str]) -> float:
    goal_tokens: set[str] = set()
    for g in goals:
        goal_tokens.update(_tokens(g))
    if not goal_tokens:
        return 0.0
    text_tokens = _tokens(text)
    if not text_tokens:
        return 0.0
    return len(text_tokens & goal_tokens) / math.sqrt(len(text_tokens) * len(goal_tokens))


def recency_bonus(created_at: datetime | None, half_life_seconds: float = 3600.0 * 24 * 7) -> float:
    """Exponential decay: 1.0 now, ~0.5 after one half-life, asymptotic to 0."""
    if created_at is None:
        return 0.0
    age = max(0.0, (datetime.now(UTC) - created_at).total_seconds())
    return math.exp(-math.log(2) * age / half_life_seconds)


def score(text: str, goals: Iterable[str], created_at: datetime | None) -> float:
    return 0.7 * lexical_overlap(text, goals) + 0.3 * recency_bonus(created_at)


def prune_by_score(
    items: list[tuple[str, datetime | None]],
    goals: Iterable[str],
    keep: int,
) -> list[tuple[str, datetime | None]]:
    """Keep the top `keep` items by score; preserves their original order."""
    if len(items) <= keep:
        return items
    goals_list = list(goals)
    ranked = sorted(items, key=lambda it: score(it[0], goals_list, it[1]), reverse=True)
    survivors = set(id(it) for it in ranked[:keep])
    return [it for it in items if id(it) in survivors]
