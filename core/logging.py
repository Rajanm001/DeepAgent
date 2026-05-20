from __future__ import annotations

import logging
import sys
from typing import Any

import structlog

from core.prompt_safety import redact_secrets


def _redact_secrets_processor(_, __, event_dict: dict[str, Any]) -> dict[str, Any]:
    """Structlog processor: scrub credential-shaped strings from any string value.

    Runs late in the pipeline so it catches values added by upstream processors
    (e.g. exception strings) as well as the original kwargs.
    """
    for key, value in list(event_dict.items()):
        if isinstance(value, str):
            event_dict[key] = redact_secrets(value)
    return event_dict


def configure_logging() -> None:
    timestamper = structlog.processors.TimeStamper(fmt="iso", utc=True)
    shared = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        timestamper,
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        _redact_secrets_processor,
    ]

    structlog.configure(
        processors=shared + [structlog.processors.JSONRenderer()],
        wrapper_class=structlog.make_filtering_bound_logger(logging.INFO),
        cache_logger_on_first_use=True,
    )

    logging.basicConfig(level=logging.INFO, stream=sys.stdout)


def get_logger(name: str):
    return structlog.get_logger(name)
