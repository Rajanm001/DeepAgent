from core.state import Message, SessionState
from memory.compaction import ContextCompactor


def test_context_compaction_reduces_messages_and_preserves_summary():
    state = SessionState()
    state.goals = ["Investigate NVIDIA vs AMD strategy", "Build market synthesis"]

    for idx in range(40):
        state.messages.append(Message(role="user", content=f"turn {idx} about GPU strategy and datacenter roadmap"))

    compactor = ContextCompactor(trigger_turns=30)
    assert compactor.should_compact(state)

    compacted = compactor.compact(state)

    assert compacted.compressed_turns > 0
    assert len(compacted.goals) > 0
    assert len(compacted.entities) > 0
    assert len(state.messages) <= 12
