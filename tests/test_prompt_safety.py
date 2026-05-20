from core.prompt_safety import redact_secrets, wrap_tool_outputs
from core.state import ToolResult


def test_redacts_openai_style_key():
    text = "API key is sk-abcdef0123456789abcdef0123456789 do not share"
    out = redact_secrets(text)
    assert "sk-abcdef" not in out
    assert "[REDACTED_OPENAI_KEY]" in out


def test_redacts_aws_access_key_id():
    out = redact_secrets("creds AKIAABCDEFGHIJKLMNOP rotate now")
    assert "AKIA" not in out
    assert "[REDACTED_AWS_KEY_ID]" in out


def test_redacts_github_token():
    out = redact_secrets("token ghp_" + "a" * 36)
    assert "ghp_aaaa" not in out
    assert "[REDACTED_GITHUB_TOKEN]" in out


def test_redaction_is_noop_for_clean_text():
    text = "Nothing sensitive here, just plain text."
    assert redact_secrets(text) == text


def test_wrap_tool_outputs_fences_each_result():
    results = [
        ToolResult(tool_name="web_search", success=True, output="hello world"),
        ToolResult(tool_name="calculator", success=False, output="bad input"),
    ]
    wrapped = wrap_tool_outputs(results, max_per_tool=200)
    assert wrapped.count("<tool-output") == 2
    assert "tool='web_search'" in wrapped
    assert "success=true" in wrapped
    assert "success=false" in wrapped


def test_wrap_tool_outputs_redacts_inside_block():
    secret = "sk-" + "x" * 32
    results = [ToolResult(tool_name="browser", success=True, output=f"see {secret} here")]
    wrapped = wrap_tool_outputs(results, max_per_tool=500)
    assert secret not in wrapped
    assert "[REDACTED_OPENAI_KEY]" in wrapped


def test_wrap_tool_outputs_empty():
    assert wrap_tool_outputs([]) == "(no tool outputs)"
