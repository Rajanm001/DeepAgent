import pytest

from agents.critic import CriticAgent
from agents.planner import PlannerAgent
from core.llm import LLMError
from core.state import AgentRole, SessionState, ToolResult


class _FakeLLM:
    def __init__(self, json_responses=None, raises=None):
        self._json_responses = list(json_responses or [])
        self._raises = raises
        self.json_calls = 0
        self.text_calls = 0

    async def complete_json(self, system, user):
        self.json_calls += 1
        if self._raises:
            raise self._raises
        if not self._json_responses:
            return {}
        return self._json_responses.pop(0)

    async def complete(self, system, user):
        self.text_calls += 1
        return "should-not-be-used"


class _FakeCtx:
    def __init__(self, llm):
        self.llm = llm


class _FakeSemantic:
    async def search(self, *_a, **_kw):
        return []


@pytest.mark.asyncio
async def test_critic_uses_single_json_call():
    llm = _FakeLLM(json_responses=[{"critique": "weak evidence", "confidence": 0.42}])
    critic = CriticAgent()
    results = [ToolResult(tool_name="web_search", success=True, output="finding")]
    critique, confidence = await critic.run(
        objective="test", reflection="ok", results=results, ctx=_FakeCtx(llm)
    )
    assert critique == "weak evidence"
    assert confidence == pytest.approx(0.42)
    assert llm.json_calls == 1
    assert llm.text_calls == 0


@pytest.mark.asyncio
async def test_critic_clamps_confidence_to_unit_interval():
    llm = _FakeLLM(json_responses=[{"critique": "x", "confidence": 9.5}])
    _, conf = await CriticAgent().run(objective="o", reflection="r", results=[], ctx=_FakeCtx(llm))
    assert conf == 1.0

    llm = _FakeLLM(json_responses=[{"critique": "x", "confidence": -3}])
    _, conf = await CriticAgent().run(objective="o", reflection="r", results=[], ctx=_FakeCtx(llm))
    assert conf == 0.0


@pytest.mark.asyncio
async def test_critic_falls_back_on_llm_error():
    llm = _FakeLLM(raises=LLMError("provider down"))
    critique, conf = await CriticAgent().run(objective="o", reflection="r", results=[], ctx=_FakeCtx(llm))
    assert "unavailable" in critique.lower()
    assert conf == pytest.approx(0.3)


@pytest.mark.asyncio
async def test_planner_recovers_from_invalid_assignee():
    llm = _FakeLLM(
        json_responses=[
            {
                "tasks": [
                    {"title": "Bad", "objective": "obj1", "assignee": "researcher"},
                    {"title": "Good", "objective": "obj2", "assignee": "tool"},
                ]
            }
        ]
    )
    state = SessionState()
    tasks = await PlannerAgent().run(state=state, user_query="q", ctx=_FakeCtx(llm))
    assert len(tasks) == 2
    assert tasks[0].assignee == AgentRole.RESEARCH  # fell back from invalid "researcher"
    assert tasks[1].assignee == AgentRole.TOOL


@pytest.mark.asyncio
async def test_planner_falls_back_when_llm_returns_no_tasks():
    llm = _FakeLLM(json_responses=[{"tasks": []}])
    state = SessionState()
    tasks = await PlannerAgent().run(state=state, user_query="orig query", ctx=_FakeCtx(llm))
    assert len(tasks) == 1
    assert tasks[0].objective == "orig query"
    assert tasks[0].assignee == AgentRole.RESEARCH
