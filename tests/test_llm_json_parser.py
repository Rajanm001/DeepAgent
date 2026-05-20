import pytest

from core.llm import LLMError, _parse_json_lenient


def test_parses_plain_json():
    assert _parse_json_lenient('{"a": 1}') == {"a": 1}


def test_strips_markdown_fences():
    raw = """```json
{"answer": "ok", "n": 3}
```"""
    assert _parse_json_lenient(raw) == {"answer": "ok", "n": 3}


def test_extracts_first_json_object_from_prose():
    raw = "Sure, here is the result:\n{\"x\": 42}\nThanks!"
    assert _parse_json_lenient(raw) == {"x": 42}


def test_empty_raises():
    with pytest.raises(LLMError):
        _parse_json_lenient("")


def test_malformed_raises():
    with pytest.raises(LLMError):
        _parse_json_lenient("not even close")
