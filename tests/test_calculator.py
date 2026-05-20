import pytest

from tools.calculator import CalculatorTool


@pytest.mark.asyncio
async def test_calculator_evaluates_simple_expression():
    tool = CalculatorTool()
    r = await tool.execute({"expression": "2 + 3 * 4"})
    assert r.success is True
    assert r.output == "14"


@pytest.mark.asyncio
async def test_calculator_rejects_letters_attribute_access():
    tool = CalculatorTool()
    r = await tool.execute({"expression": "__import__('os').system('ls')"})
    assert r.success is False
    assert "disallowed" in r.output.lower()


@pytest.mark.asyncio
async def test_calculator_rejects_assignment():
    tool = CalculatorTool()
    r = await tool.execute({"expression": "x = 1"})
    assert r.success is False
    assert "disallowed" in r.output.lower()


@pytest.mark.asyncio
async def test_calculator_rejects_overlong_input():
    tool = CalculatorTool()
    r = await tool.execute({"expression": "1+" * 200 + "1"})
    assert r.success is False
    assert "too long" in r.output.lower()


@pytest.mark.asyncio
async def test_calculator_handles_missing_expression():
    tool = CalculatorTool()
    r = await tool.execute({})
    assert r.success is False
    assert "missing" in r.output.lower()


@pytest.mark.asyncio
async def test_calculator_handles_eval_error_gracefully():
    tool = CalculatorTool()
    # Syntactically allowed characters but semantically invalid.
    r = await tool.execute({"expression": "1 / 0"})
    assert r.success is False
    assert "evaluate" in r.output.lower() or "zero" in r.output.lower()
