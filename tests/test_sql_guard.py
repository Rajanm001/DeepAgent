from tools.sql import SQLTool


def _make_tool():
    # DSN never connects — we only exercise the validator.
    return SQLTool("postgresql+asyncpg://localhost/none")


def test_select_allowed():
    assert _make_tool()._validate("SELECT 1") is None


def test_with_cte_allowed():
    assert _make_tool()._validate("WITH t AS (SELECT 1) SELECT * FROM t") is None


def test_trailing_semicolon_is_stripped():
    assert _make_tool()._validate("SELECT 1;") is None


def test_multiple_statements_rejected():
    assert _make_tool()._validate("SELECT 1; SELECT 2") is not None


def test_ddl_rejected():
    assert _make_tool()._validate("DROP TABLE users") is not None
    assert _make_tool()._validate("CREATE TABLE x (id int)") is not None
    assert _make_tool()._validate("INSERT INTO x VALUES (1)") is not None


def test_keyword_in_string_still_blocked():
    # Conservative: we block on token match regardless of context.
    assert _make_tool()._validate("SELECT 'drop me'") is not None


def test_empty_rejected():
    assert _make_tool()._validate("   ") is not None
