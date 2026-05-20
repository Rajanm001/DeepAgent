# Architecture Decision Records

Lightweight ADRs. Each entry: context, decision, consequences.

## ADR-001 — Harness pattern over a hand-rolled graph

**Context.** Early agent frameworks (e.g. raw LangChain chains) couple control flow to a specific library. We want to swap LLM providers, add agents, and refactor message flow without rewriting the orchestrator.

**Decision.** Centralise dependencies in a single `HarnessContext` dataclass (`llm`, `tool_executor`, `checkpoint_store`, `semantic_store`, `compactor`) and pass it to every agent. The `DeepResearchRuntime` is the only place that knows the overall turn shape.

**Consequences.** Agents are unit-testable in isolation. Adding a new tool or swapping the embedding model is a one-line change. Trade-off: there is no built-in graph visualiser; we emit envelopes to the bus instead.

## ADR-002 — Dynamic tool selection via JSON-mode LLM call

**Context.** Hard-wiring tool choice ("always call web_search first") collapses to a brittle script. Letting the model choose freely produces hallucinated tool calls.

**Decision.** The `ToolAgent` is given the registered tool names + descriptions and asked, in strict JSON mode, to produce a list of `{tool_name, payload}`. The executor validates the names against the registry and drops unknowns.

**Consequences.** New tools become available the moment they are registered. The JSON contract means malformed model output is caught by `_parse_json_lenient` and surfaces as an `LLMError` instead of an opaque failure deep in the executor.

## ADR-003 — OpenAI Responses API with strict JSON mode; Anthropic with prompt + repair

**Context.** OpenAI exposes `response_format={"type": "json_object"}`; Anthropic Messages does not (as of writing) have an equivalent strict mode.

**Decision.** `LLMRouter.complete_json` uses `response_format` for OpenAI and appends an explicit JSON-only instruction to the system prompt for Anthropic. Both paths run through a shared lenient parser that strips ```` ``` ```` fences and extracts the first valid object if the model leaks prose.

**Consequences.** We get tight JSON contracts on OpenAI and best-effort-with-repair on Anthropic. If a third provider lands, only the parser and one branch need to change.

## ADR-004 — Postgres for checkpoints, Weaviate for semantic memory

**Context.** Two memory shapes: (a) "give me the exact state at thread X" — relational, transactional; (b) "give me the most semantically related findings for query Y" — vector search.

**Decision.** Use Postgres (SQLAlchemy 2.0 async + asyncpg) for checkpoints, with `user_id` indexed for cheap session listings. Use Weaviate (v4 async client, `Configure.Vectorizer.none()`, BYO embeddings from OpenAI `text-embedding-3-small`) for per-`thread_id` semantic memory.

**Consequences.** Two infra dependencies in Compose. We keep the surface area small by isolating each behind a single class with `init()` / `dispose()` and a narrow public API. Weaviate is treated as optional: if it can't connect at startup the store flips into a no-op mode.

## ADR-005 — Async-first everywhere

**Context.** The hot path is I/O-bound (LLM, HTTP, Postgres, Weaviate). Threads add complexity for no throughput win.

**Decision.** Every public method is `async`. Sync-only libraries (`duckduckgo_search`, `arxiv`, `numexpr`, `BeautifulSoup`) are wrapped in `asyncio.to_thread`. Bounded parallelism via `asyncio.Semaphore`; gather + `return_exceptions=True` for fan-out.

**Consequences.** Single event loop, easy to reason about cancellation. We pay the cost of carefully wrapping sync deps but avoid surprise blocking calls.

## ADR-006 — In-process message bus (bounded), per-trace snapshots persisted in state

**Context.** We want agent-to-agent envelopes for `/trace` replay without standing up Redis or Kafka.

**Decision.** `AgentMessageBus` is a `collections.deque(maxlen=2048)` — a rolling window inside one runtime. The runtime snapshots `bus.by_trace(trace_id)` into `state.execution_memory[trace_id]` at the end of each turn so the trace is durable in the checkpoint.

**Consequences.** Zero infra overhead, no cross-process visibility. If we ever need horizontal scale, swap `AgentMessageBus` for a Redis pub/sub implementation behind the same interface — the runtime won't need to change.

## ADR-007 — Single-node in-memory rate limiter (for now)

**Context.** Public-facing endpoints need throttling. A full Redis token bucket is overkill for a v1.0 deployable on one box.

**Decision.** `InMemoryRateLimiter` keeps a per-IP `deque` of timestamps and rejects with 429 once `RATE_LIMIT_PER_MINUTE` is exceeded.

**Consequences.** Works for single-node. Documented in `ARCHITECTURE.md` and `ROADMAP.md` as something to replace before going multi-node.
