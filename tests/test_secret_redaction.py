import asyncio
import logging

import structlog

from core.logging import _redact_secrets_processor, configure_logging


def test_redact_processor_masks_string_values():
    event = {"event": "saved", "token": "sk-" + "a" * 32, "safe": "hello"}
    out = _redact_secrets_processor(None, None, event)
    assert "sk-aaaa" not in out["token"]
    assert "[REDACTED_OPENAI_KEY]" in out["token"]
    assert out["safe"] == "hello"


def test_redact_processor_skips_non_string_values():
    event = {"event": "x", "count": 7, "ratio": 0.5, "flag": True}
    out = _redact_secrets_processor(None, None, dict(event))
    assert out == event


def test_configure_logging_installs_processor(caplog):
    configure_logging()
    log = structlog.get_logger("test")

    with caplog.at_level(logging.INFO):
        # structlog with JSONRenderer goes to stdlib logging under the hood, so we
        # can't easily capture rendered output via caplog. Instead verify the
        # processor chain contains our redactor.
        from structlog._config import _CONFIG  # type: ignore[attr-defined]

        processor_names = [getattr(p, "__name__", type(p).__name__) for p in _CONFIG.default_processors]
        assert "_redact_secrets_processor" in processor_names

    # Smoke test: emitting does not raise even with sensitive values.
    async def emit():
        log.info("with_secret", token="sk-" + "z" * 40)

    asyncio.run(emit())
