# DeepResearch-X

![Python](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-async-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-checkpoints-336791?logo=postgresql&logoColor=white)
![Weaviate](https://img.shields.io/badge/Weaviate-semantic%20memory-00A98F)
![Ruff](https://img.shields.io/badge/lint-ruff-D7FF64)

An async multi-agent research harness for long-running research threads. Six specialised agents share a typed state object, dispatch up to eight tools, and persist their work in Postgres + Weaviate so a thread can be resumed after thousands of turns.

This is a deployable single-node service, not a hosted product. It is designed to be readable, tested, and easy to extend — see [ARCHITECTURE.md](ARCHITECTURE.md) and [DECISIONS.md](DECISIONS.md) for the reasoning.

## What it does

For each `/chat` call the runtime executes one full turn:

1. **Planner** decomposes the question into one or more tasks (JSON-mode LLM call).
2. **Research** queries semantic memory for prior findings and frames the next action.
3. **Tool Agent** chooses a subset of the eight registered tools (JSON-mode) and runs them in parallel through `ToolExecutor` (bounded `asyncio.Semaphore`, per-call timeout, retries on transient errors).
4. **Reflection** writes a self-correction memo grounded in the tool outputs.
5. **Critic** returns a critique plus a confidence score.
6. **Synthesizer** produces the structured final answer (TL;DR, Findings, Caveats, Follow-ups).

Successful tool outputs are pushed to per-`thread_id` semantic memory. When the live message window crosses `COMPACTION_TRIGGER_TURNS`, the `ContextCompactor` rolls goals/entities/findings/reasoning into a `CompactedContext` and trims the message log to the last 12 turns. The whole `SessionState` is then checkpointed to Postgres.

## Tools

| Tool | What it does | Safety notes |
|------|--------------|--------------|
| `web_search` | DDGS-backed web search, wrapped in `asyncio.to_thread`. | `max_results` clamped to 1–10. |
| `paper_search` | arXiv via the `arxiv` library, wrapped in `asyncio.to_thread`. | `max_results` clamped to 1–15. |
| `browser` | `httpx` GET + BeautifulSoup excerpt. | Rejects non-http(s) schemes, hostnames resolving to private/loopback/link-local/reserved/multicast IPs, and non-text content types. Custom User-Agent. |
| `memory_search` | Vector search over the thread's Weaviate collection. | No-op if Weaviate is disabled. |
| `sql` | Read-only SELECT/WITH against the analytics DB. | Rejects multi-statements, DDL/DML keywords, and empty queries. Sets Postgres `statement_timeout`. Row-caps results. |
| `calculator` | `numexpr.evaluate` for arithmetic. | 256-char input cap; character allowlist. |
| `summarization` | LLM-backed compression of long passages. | Bounded output tokens. |
| `knowledge_graph` | Lightweight NetworkX entity/relation extraction. | Pure local, no network. |

## API

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/health` | Liveness + semantic-memory mode (`ready` / `disabled`). |
| POST | `/session` | Create or resume a session by `thread_id`. |
| POST | `/chat` | Run one full turn. |
| POST | `/memory` | Semantic search inside a thread's memory. |
| POST | `/trace` | Return the recorded `ExecutionTrace`s for a thread. |

Every response carries an `x-request-id` header; the same id is bound into structlog contextvars so every log line for the request is correlated.

### Examples

```bash
# create a session
curl -X POST http://localhost:8000/session \
  -H "Content-Type: application/json" \
  -d '{"user_id":"analyst_01"}'

# run a turn
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"thread_id":"thr_xxx","user_id":"analyst_01","message":"Compare NVIDIA vs AMD strategy in AI datacenter markets"}'

# inspect semantic memory
curl -X POST http://localhost:8000/memory \
  -H "Content-Type: application/json" \
  -d '{"thread_id":"thr_xxx","query":"pricing strategy","limit":5}'
```

## Setup

### Local

```bash
cd deepresearch-x
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # macOS/Linux
pip install -e ".[dev]"
cp .env.example .env             # fill in the keys you actually need
python main.py
```

### Docker

```bash
cd deepresearch-x
docker compose up --build
```

Compose brings up the API on `:8000`, Postgres, and Weaviate. If Weaviate fails to start, the API still boots in degraded mode (semantic memory returns empty hits, a warning is logged).

## Configuration

All configuration is via environment variables (see `.env.example`). The notable ones:

| Variable | Default | Purpose |
|----------|---------|---------|
| `LLM_PROVIDER` | `openai` | `openai` or `anthropic`. |
| `LLM_MODEL` | `gpt-4.1-mini` | Model name for the chosen provider. |
| `POSTGRES_DSN` | `postgresql+asyncpg://...` | Checkpoint store DSN. |
| `WEAVIATE_URL` | `http://localhost:8080` | Semantic memory endpoint. |
| `REQUEST_TIMEOUT_SECONDS` | `30` | Per-tool timeout. |
| `TURN_TIMEOUT_SECONDS` | `180` | Hard cap on a single `/chat` turn. |
| `MAX_PARALLEL_TOOLS` | `4` | Tool executor concurrency. |
| `COMPACTION_TRIGGER_TURNS` | `30` | Message count that triggers compaction. |
| `RATE_LIMIT_PER_MINUTE` | `60` | Per-IP request budget. |
| `RATE_LIMIT_MAX_CLIENTS` | `10000` | Upper bound on tracked client buckets (FIFO eviction). |
| `CIRCUIT_BREAKER_FAILURE_THRESHOLD` | `5` | Consecutive LLM failures before the breaker opens. |
| `CIRCUIT_BREAKER_COOLDOWN_SECONDS` | `30` | Time the breaker stays open before allowing a probe. |

## Testing

```bash
python -m ruff check .
python -m pytest -q
```

CI runs both on every PR (`.github/workflows/ci.yml`). The current suite (69 tests) covers compaction (including a 1000+ turn stress test), memory aging, tool executor failure normalization, SSRF rejection (including redirect-chain rebinding), SQL guard semantics, calculator allow-list, JSON parser edge cases, circuit breaker behaviour, prompt-injection fencing, secret redaction, lifecycle hooks, rate-limiter eviction, and per-agent LLM-failure resilience.

## Repository layout

```
deepresearch-x/
  agents/      planner, research, tool_agent, reflection, critic, synthesizer
  tools/       eight tool implementations
  memory/      compaction, checkpoint (Postgres), semantic (Weaviate)
  core/        runtime, state, harness, tooling, bus, llm, config, logging
  api/         FastAPI app, schemas, middleware
  tests/
  docker/
  .github/
```

## Limitations

This is v1.0 of a single-node service. Things it deliberately does not do:

- **No authentication or authorisation.** `user_id` is whatever the caller sends. Put real auth in front before exposing it.
- **No multi-node coordination.** The rate limiter and per-thread lock are in-process. For HA, swap them for Redis-backed equivalents (see [ROADMAP.md](ROADMAP.md)).
- **No streaming responses.** `/chat` blocks until the synthesizer is done.
- **No tool sandboxing.** All current tools are read-only; if you add a code-exec tool, run it in an ephemeral container.
- **Embeddings are pinned to OpenAI `text-embedding-3-small`.** Pluggable embeddings is a roadmap item.

## Known issues / sharp edges

- **Anthropic strict-JSON.** Anthropic Messages has no `response_format` equivalent today. We prompt for JSON and run the same lenient repair parser used for OpenAI. Worst case, a single bad turn surfaces as `LLMError` — it does not corrupt the session.
- **Weaviate startup race.** If Weaviate is still booting when the API starts, semantic memory will permanently disable for that process. Restart the API once Weaviate is ready.
- **DuckDuckGo rate-limiting.** `ddgs` can throttle bursty traffic. The tool returns a failed `ToolResult` (the runtime continues); it does not retry indefinitely.

## When not to use this

- You need sub-second p99 chat responses. The pipeline runs six agents and one-or-more tools per turn; latency is dominated by the LLM provider.
- You need horizontal autoscaling out of the box. v1.0 is intentionally single-node.
- You need a chatbot UI. This ships an HTTP API; bring your own frontend.

## Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md) — component map, state model, turn lifecycle, reliability primitives.
- [DECISIONS.md](DECISIONS.md) — ADR-style entries for every non-obvious choice.
- [ROADMAP.md](ROADMAP.md) — near/mid/far-term plans.
- [CHANGELOG.md](CHANGELOG.md) — release notes.
- [CONTRIBUTING.md](CONTRIBUTING.md) — dev setup, style, how to add a tool or agent.
- [FINAL_AUDIT_REPORT.md](FINAL_AUDIT_REPORT.md) — engineering audit of this codebase.
- [AUTHENTICITY_AUDIT.md](AUTHENTICITY_AUDIT.md) — forensic third-pass audit (DeepAgents usage, AI-trace scan, security re-verification, persona reviews).

## License

MIT.
