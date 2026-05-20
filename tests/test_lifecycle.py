import pytest

from core.lifecycle import EventBus, EventKind, RuntimeEvent


@pytest.mark.asyncio
async def test_event_bus_dispatches_to_all_hooks_in_subscription_order():
    seen: list[str] = []

    async def hook_a(event: RuntimeEvent):
        seen.append(f"a:{event.kind.value}")

    async def hook_b(event: RuntimeEvent):
        seen.append(f"b:{event.kind.value}")

    bus = EventBus()
    bus.subscribe(hook_a)
    bus.subscribe(hook_b)
    await bus.emit(RuntimeEvent(kind=EventKind.TURN_STARTED, thread_id="t1"))
    assert seen == ["a:turn_started", "b:turn_started"]


@pytest.mark.asyncio
async def test_event_bus_swallows_hook_errors():
    seen: list[str] = []

    async def broken(_event: RuntimeEvent):
        raise RuntimeError("hook is broken")

    async def healthy(event: RuntimeEvent):
        seen.append(event.kind.value)

    bus = EventBus()
    bus.subscribe(broken)
    bus.subscribe(healthy)
    # Must not raise even though the first hook explodes.
    await bus.emit(RuntimeEvent(kind=EventKind.TURN_COMPLETED, thread_id="t1"))
    assert seen == ["turn_completed"]


@pytest.mark.asyncio
async def test_event_bus_noop_when_empty():
    bus = EventBus()
    await bus.emit(RuntimeEvent(kind=EventKind.CHECKPOINT_SAVED, thread_id="t1"))


def test_runtime_event_defaults():
    ev = RuntimeEvent(kind=EventKind.AGENT_STARTED, thread_id="t1")
    assert ev.trace_id is None
    assert ev.payload == {}
    assert ev.at is not None
