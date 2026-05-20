# Changelog

All notable changes to this project will be documented here. Format loosely follows Keep a Changelog; the project uses semantic versioning.

## [1.0.0]

### Added

- Six-agent runtime (Planner, Research, Tool, Reflection, Critic, Synthesizer) wired through a shared `HarnessContext`.
- Eight tools: web search, paper search, browser fetch, semantic memory search, SQL (read-only), calculator, LLM summarization, lightweight knowledge graph.
- `ToolExecutor` with bounded parallelism (`asyncio.Semaphore`), per-call timeout, and tenacity retries on transient errors.
- `LLMRouter` with OpenAI Responses + Anthropic Messages, strict JSON mode for OpenAI, lenient JSON repair shared across providers, retries.
- `CheckpointStore` (SQLAlchemy 2.0 async + asyncpg) with indexed `user_id` and `dispose()` lifecycle.
- `SemanticMemoryStore` (Weaviate v4 async, BYO embeddings) with graceful disabled-mode when Weaviate is unreachable.
- `ContextCompactor` triggering at 30 turns; keeps the last 12 messages and rolls goals/entities/findings/reasoning into a `CompactedContext`.
- FastAPI app with `/health`, `/session`, `/chat`, `/memory`, `/trace`, request-context middleware (correlation id + structured access log), and per-IP in-memory rate limiter.
- Per-`thread_id` `asyncio.Lock` to prevent concurrent same-thread chat races.
- Docker Compose stack (api + Postgres + Weaviate), GitHub Actions CI (Ruff + pytest).
- Test suite covering compaction (incl. 1000+ turn stress), tool executor failure normalization, SSRF rejection, SQL guard, JSON parser edge cases.

### Security

- `BrowserTool` rejects non-http(s) schemes and hostnames that resolve to private/loopback/link-local/reserved/multicast IPs; enforces content-type allowlist; bounds excerpt length; sets explicit User-Agent.
- `SQLTool` rejects multi-statements, DDL/DML keywords, and empty queries; sets Postgres `statement_timeout`; row-caps results.
- `CalculatorTool` caps input length and validates characters before handing to `numexpr`.
- `.env.example` ships no secrets; the app refuses to call providers without explicit configuration.
