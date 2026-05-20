# Architecture

DeepResearch-X is an async, multi-agent research harness. A single chat turn flows through six specialised agents that share state via a typed harness context, an in-process message bus, a Postgres checkpoint, and a Weaviate-backed semantic memory.

## Component map

```
                ┌──────────────┐
                │   FastAPI    │  /chat /memory /trace /session /health
                └──────┬───────┘
                       │
              ┌────────▼─────────┐
              │ DeepResearch     │   per-turn orchestration
              │ Runtime          │
              └─┬────┬────┬───┬──┘
   Planner ────┘    │    │   └───── Synthesizer
   Research ────────┤    │
   Tool Agent ──────┤    │
   Reflection ──────┤    │
   Critic ──────────┘    │
                         │
       ┌─────────────────┼─────────────────┐
       │                 │                 │
  ┌────▼────┐      ┌─────▼─────┐      ┌────▼──────┐
  │ Tool    │      │ Checkpoint│      │ Semantic  │
  │ Executor│      │ (Postgres)│      │ (Weaviate)│
  └────┬────┘      └───────────┘      └───────────┘
       │
  ┌────▼────────────────────────────────────────┐
  │ 8 tools: web, paper, browser, memory,       │
  │ sql, calculator, summarization, KG          │
  └─────────────────────────────────────────────┘
```

## State model

Everything flows through `core/state.py`:

- `SessionState` is the single source of truth per `thread_id` (messages, goals, traces, compacted snapshot, short-term memory, execution memory).
- `ExecutionTrace` records one full turn: ReAct steps, tool results, reflection notes, critique, confidence.
- `CompactedContext` is what survives compaction: goals, entities, important findings, reasoning history, decision traces.

State is persisted via `CheckpointStore` (SQLAlchemy 2.0 async + asyncpg) and indexed by `user_id` for cheap "list my sessions" queries.

## Turn lifecycle (one `/chat` call)

1. **Planner** decomposes the user query into one or more `AgentTask` items via a JSON-mode LLM call.
2. **Research** queries semantic memory for prior findings and produces a `ReActStep` with the next action.
3. **Tool Agent** selects up to N tools from the registry (also JSON-mode) and dispatches them through `ToolExecutor` (parallel with bounded `asyncio.Semaphore`, per-call timeout, retries on transient errors).
4. **Reflection** produces a self-correction memo grounded in the tool outputs.
5. **Critic** returns `(critique, confidence)`.
6. **Synthesizer** writes the final structured answer (TL;DR, Findings, Caveats, Follow-ups).
7. Successful tool outputs are pushed into semantic memory (`thread_id`-scoped).
8. If `len(state.messages) >= compaction_trigger_turns`, `ContextCompactor` rolls the conversation forward.
9. The checkpoint is saved with a one-line summary.

All inter-agent messages are also published to `AgentMessageBus` (bounded `deque`) and snapshotted into `state.execution_memory[trace_id]` so `/trace` can replay the turn.

## Reliability primitives

- **Retries**: `tenacity` exponential backoff on `TimeoutError` / `ConnectionError` for both LLM calls and tool executions (3 attempts max).
- **Timeouts**: every tool call wrapped in `asyncio.wait_for(timeout=REQUEST_TIMEOUT_SECONDS)`.
- **Bounded parallelism**: `asyncio.Semaphore(MAX_PARALLEL_TOOLS)` in the executor.
- **Graceful degradation**: if Weaviate is unreachable on startup, `SemanticMemoryStore` flips into a disabled mode (search returns `[]`, put is a no-op, warning logged) and the rest of the runtime keeps working.
- **JSON contracts**: OpenAI uses `response_format={"type": "json_object"}`; Anthropic uses a system suffix; both pass through a lenient parser that strips code fences and extracts the largest brace block.
- **SSRF defence**: `BrowserTool` rejects non-http(s) schemes, hostnames that resolve to private/loopback/link-local/reserved/multicast IPs, and non-text content types.
- **SQL safety**: `SQLTool` allows only single-statement `SELECT`/`WITH`, blocks DDL/DML keywords, sets a Postgres `statement_timeout`, and row-caps the result.

## Observability

- `structlog` JSON logging configured at startup.
- `RequestContextMiddleware` attaches a `request_id` (from header or generated), binds it into contextvars so every downstream log carries it, and emits a `request_completed` record with status + duration.
- `InMemoryRateLimiter` does a per-IP sliding window (single-node only; swap for Redis in HA).

## What's deliberately out of scope (v1.0)

- No distributed task queue. All work happens inside the request lifecycle.
- No multi-tenant authz. Add a real auth middleware before exposing to untrusted users.
- No managed secrets. `.env` is the only injection point.
- No streaming responses. The API returns once the synthesizer is done.
