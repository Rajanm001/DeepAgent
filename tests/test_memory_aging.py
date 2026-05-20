from datetime import UTC, datetime, timedelta

from memory.aging import lexical_overlap, prune_by_score, recency_bonus, score


def test_lexical_overlap_zero_when_no_shared_tokens():
    assert lexical_overlap("alpha beta gamma", ["xyz qrs"]) == 0.0


def test_lexical_overlap_higher_for_better_matches():
    high = lexical_overlap("transformer model attention", ["transformer attention paper"])
    low = lexical_overlap("transformer model attention", ["random unrelated topic"])
    assert high > low > 0 or (high > 0 and low == 0)


def test_recency_bonus_decays_with_age():
    now = datetime.now(UTC)
    fresh = recency_bonus(now)
    week_old = recency_bonus(now - timedelta(days=7))
    month_old = recency_bonus(now - timedelta(days=30))
    assert fresh > week_old > month_old
    assert abs(week_old - 0.5) < 0.05  # one half-life => ~0.5


def test_score_prefers_recent_and_relevant():
    goals = ["agentic systems with tools"]
    now = datetime.now(UTC)
    recent_relevant = score("agentic tools framework", goals, now)
    old_relevant = score("agentic tools framework", goals, now - timedelta(days=60))
    recent_irrelevant = score("unrelated weather news", goals, now)
    assert recent_relevant > old_relevant
    assert recent_relevant > recent_irrelevant


def test_prune_keeps_top_k_and_preserves_order():
    now = datetime.now(UTC)
    items = [
        ("python async patterns", now - timedelta(days=90)),  # old, off-topic
        ("transformer attention mechanism deep dive", now),  # recent, on-topic
        ("weather forecast next week", now),  # recent, off-topic
        ("transformer architectures survey", now - timedelta(days=2)),  # recent, on-topic
    ]
    kept = prune_by_score(items, goals=["transformer attention"], keep=2)
    assert len(kept) == 2
    texts = [t for t, _ in kept]
    assert any("transformer" in t for t in texts)
    # Original ordering preserved among survivors
    assert kept == [item for item in items if item in kept]


def test_prune_noop_when_below_cap():
    items = [("a", None), ("b", None)]
    assert prune_by_score(items, goals=["x"], keep=5) == items
