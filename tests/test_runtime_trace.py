from core.state import AgentRole, AgentTask


def test_agent_role_values_are_stable():
    assert AgentRole.PLANNER.value == "planner"
    assert AgentRole.SYNTHESIZER.value == "synthesizer"


def test_agent_task_defaults():
    task = AgentTask(title="Find papers", objective="Latest agentic papers", assignee=AgentRole.RESEARCH)
    assert task.completed is False
    assert task.task_id.startswith("tsk_")
