from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "DeepResearch-X"
    env: str = Field(default="dev", alias="ENV")
    host: str = "0.0.0.0"
    port: int = 8000

    openai_api_key: str = Field(default="", alias="OPENAI_API_KEY")
    anthropic_api_key: str = Field(default="", alias="ANTHROPIC_API_KEY")
    llm_provider: str = Field(default="openai", alias="LLM_PROVIDER")
    llm_model: str = Field(default="gpt-4.1-mini", alias="LLM_MODEL")

    postgres_dsn: str = Field(
        default="postgresql+asyncpg://postgres:postgres@localhost:5432/deepresearch",
        alias="POSTGRES_DSN",
    )
    weaviate_url: str = Field(default="http://localhost:8080", alias="WEAVIATE_URL")
    weaviate_api_key: str = Field(default="", alias="WEAVIATE_API_KEY")

    langsmith_api_key: str = Field(default="", alias="LANGSMITH_API_KEY")
    langsmith_project: str = Field(default="deepresearch-x", alias="LANGSMITH_PROJECT")

    request_timeout_seconds: int = Field(default=30, alias="REQUEST_TIMEOUT_SECONDS")
    turn_timeout_seconds: int = Field(default=180, alias="TURN_TIMEOUT_SECONDS")
    max_parallel_tools: int = Field(default=4, alias="MAX_PARALLEL_TOOLS")
    compaction_trigger_turns: int = Field(default=30, alias="COMPACTION_TRIGGER_TURNS")

    rate_limit_per_minute: int = Field(default=60, alias="RATE_LIMIT_PER_MINUTE")
    rate_limit_max_clients: int = Field(default=10000, alias="RATE_LIMIT_MAX_CLIENTS")

    circuit_breaker_failure_threshold: int = Field(default=5, alias="CIRCUIT_BREAKER_FAILURE_THRESHOLD")
    circuit_breaker_cooldown_seconds: float = Field(default=30.0, alias="CIRCUIT_BREAKER_COOLDOWN_SECONDS")


settings = Settings()
