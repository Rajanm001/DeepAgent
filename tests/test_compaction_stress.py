from core.state import Message, SessionState
from memory.compaction import ContextCompactor


def test_handles_1000_plus_turns_without_unbounded_growth():
    state = SessionState()
    state.goals = ["Track quarterly GPU shipments", "Identify supply constraints"]

    compactor = ContextCompactor(trigger_turns=30)
    for idx in range(1200):
        state.messages.append(
            Message(role="user", content=f"Q{idx}: GPU supply for datacenter customers in 2025")
        )
        if compactor.should_compact(state):
            compactor.compact(state)

    # After repeated compaction the live message window must stay bounded.
    assert len(state.messages) <= 12
    # And a compacted snapshot must preserve goals + entities.
    assert state.compacted_context is not None
    assert state.compacted_context.goals
    assert state.compacted_context.entities
