from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel
from tenacity import AsyncRetrying, retry_if_exception_type, stop_after_attempt, wait_exponential

from core.circuit_breaker import AsyncCircuitBreaker, CircuitOpenError

if TYPE_CHECKING:  # pragma: no cover - import-time only
    from anthropic import AsyncAnthropic
    from openai import AsyncOpenAI

log = logging.getLogger(__name__)


class LLMConfig(BaseModel):
    provider: str = "openai"
    model: str = "gpt-4.1-mini"
    temperature: float = 0.2
    max_tokens: int = 1200
    circuit_breaker_failure_threshold: int = 5
    circuit_breaker_cooldown_seconds: float = 30.0


class LLMError(RuntimeError):
    pass


class LLMRouter:
    """Thin adapter over OpenAI Responses and Anthropic Messages with retries.

    JSON mode is opt-in via complete_json; for OpenAI we set response_format and for
    Anthropic we prompt+repair, since Anthropic doesn't offer a strict JSON mode.

    An async circuit breaker wraps every call so a provider outage fails fast
    after a few consecutive errors instead of paying full retry latency on
    every request.
    """

    def __init__(self, config: LLMConfig, openai_client: AsyncOpenAI, anthropic_client: AsyncAnthropic):
        self._config = config
        self._openai = openai_client
        self._anthropic = anthropic_client
        self._breaker = AsyncCircuitBreaker(
            failure_threshold=config.circuit_breaker_failure_threshold,
            cooldown_seconds=config.circuit_breaker_cooldown_seconds,
        )

    @property
    def provider(self) -> str:
        return self._config.provider

    @property
    def breaker_state(self) -> str:
        return self._breaker.state

    async def _with_retry(self, fn):
        async def _run() -> Any:
            async for attempt in AsyncRetrying(
                wait=wait_exponential(multiplier=0.5, min=0.5, max=4),
                stop=stop_after_attempt(3),
                retry=retry_if_exception_type((TimeoutError, ConnectionError)),
                reraise=True,
            ):
                with attempt:
                    return await fn()

        try:
            return await self._breaker.call(_run)
        except CircuitOpenError as exc:
            raise LLMError("LLM circuit breaker is open; provider appears unhealthy") from exc

    async def complete(self, system: str, user: str) -> str:
        async def _call() -> str:
            if self._config.provider == "anthropic":
                resp = await self._anthropic.messages.create(
                    model=self._config.model,
                    temperature=self._config.temperature,
                    max_tokens=self._config.max_tokens,
                    system=system,
                    messages=[{"role": "user", "content": user}],
                )
                return "\n".join(
                    block.text for block in resp.content if getattr(block, "type", "") == "text"
                )
            resp = await self._openai.responses.create(
                model=self._config.model,
                temperature=self._config.temperature,
                max_output_tokens=self._config.max_tokens,
                input=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            )
            return resp.output_text

        return await self._with_retry(_call)

    async def complete_json(self, system: str, user: str) -> dict[str, Any]:
        json_system = system + "\nRespond with valid JSON only. No prose, no code fences."

        async def _call() -> str:
            if self._config.provider == "anthropic":
                resp = await self._anthropic.messages.create(
                    model=self._config.model,
                    temperature=self._config.temperature,
                    max_tokens=self._config.max_tokens,
                    system=json_system,
                    messages=[{"role": "user", "content": user}],
                )
                return "\n".join(
                    block.text for block in resp.content if getattr(block, "type", "") == "text"
                )
            resp = await self._openai.responses.create(
                model=self._config.model,
                temperature=self._config.temperature,
                max_output_tokens=self._config.max_tokens,
                response_format={"type": "json_object"},
                input=[
                    {"role": "system", "content": json_system},
                    {"role": "user", "content": user},
                ],
            )
            return resp.output_text

        raw = await self._with_retry(_call)
        return _parse_json_lenient(raw)


def _parse_json_lenient(raw: str) -> dict[str, Any]:
    if not raw:
        raise LLMError("Empty LLM response")
    raw = raw.strip()
    # Strip common markdown fences if a model ignores instructions.
    if raw.startswith("```"):
        raw = raw.strip("`")
        if raw.lower().startswith("json"):
            raw = raw[4:]
        raw = raw.strip()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        start = raw.find("{")
        end = raw.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise LLMError(f"Could not parse JSON from LLM output: {raw[:200]}") from None
        try:
            return json.loads(raw[start : end + 1])
        except json.JSONDecodeError as exc:
            raise LLMError(f"Malformed JSON from LLM: {exc}") from exc
