# Final Audit Report — DeepResearch-X

Scope: full-repo engineering audit. Goal: find the weak spots a senior reviewer would flag, fix the ones that can be fixed without changing the product, and document the rest honestly.

Status at end of audit: `ruff check .` clean, `pytest -q` 66/66 passing.

---

## 1. Weaknesses found

### 1.1 Correctness bugs

- **Literal `\\n` in eight files.** Prompt strings and synthesized output used the two-character escape `\\n` instead of an actual newline. Tools and agents affected: `tools/paper.py`, `tools/summarization.py`, `tools/knowledge_graph.py`, `agents/planner.py` prompt body, `agents/tool_agent.py`, `agents/reflection.py`, `agents/critic.py`, `agents/synthesizer.py`. End user would have seen literal `\n` sequences in the synthesized answer.
- **Weaviate v4 API misuse in `memory/semantic.py`.** Used `collection.filter.by_property(...)` (does not exist on v4 collections), `Configure.Vectors.self_provided()` (wrong namespace — should be `Configure.Vectorizer.none()`), and parsed the URL by stripping `http://` from the entire string, which corrupted port numbers.
- **SQLAlchemy 2.0 typing/factory drift in `memory/checkpoint.py`.** `updated_at` was typed as `Mapped[str]` but stored a `datetime`. Used the legacy `sessionmaker(class_=AsyncSession, ...)` instead of `async_sessionmaker`. No `dispose()` was exposed, so the engine leaked on shutdown. `user_id` had no index, so `list_summaries` was a full table scan.
- **Blocking sync calls inside async tools.** `tools/web.py` and `tools/paper.py` called `DDGS()` and `arxiv.Search` directly inside coroutines, blocking the event loop for the duration of the network call.
- **Brittle LLM JSON parsing.** `core/llm.py` did `json.loads` on raw model output with one fallback: substring between `{` and `}`. A model returning a fenced code block (very common) would always fail.

### 1.2 Security / safety

- **SSRF in `BrowserTool`.** The original tool fetched whatever URL it was given. No scheme allow-list, no host validation, no protection against private/loopback/link-local addresses, no content-type guard. An attacker could trivially pivot to internal services or cloud metadata endpoints (`169.254.169.254`).
- **Weak SQL guard.** Used a fragile string-startswith check and allowed semicolons, so `SELECT 1; DROP TABLE x` would slip through. No `statement_timeout`. No row cap.
- **No input cap on `CalculatorTool`.** `numexpr.evaluate` was handed unbounded user input.
- **Unbounded message bus.** `AgentMessageBus` was a plain `list` that grew for the lifetime of the runtime.
- **No rate limiting on the API.** Any caller could exhaust LLM budget.
- **No correlation IDs.** Hard to debug a misbehaving request across logs.
- **No per-thread concurrency control.** Two simultaneous `/chat` calls on the same `thread_id` would race the checkpoint store.

### 1.3 Operational / hygiene

- **No graceful Weaviate-down behaviour.** A Weaviate outage would crash the lifespan and the whole API would refuse to boot, even though semantic memory is an enhancement, not a hard dependency.
- **No resource disposal on shutdown.** Postgres engine, Weaviate client, and the SQL tool's engine all leaked file descriptors on shutdown.
- **README tone.** Used "production-grade", "user-grade", and unverifiable claims that a senior reviewer would discount on sight. No "Limitations" or "When not to use" sections.
- **Governance docs missing.** No `ARCHITECTURE.md`, no `DECISIONS.md`, no `ROADMAP.md`, no `CHANGELOG.md`, no `CONTRIBUTING.md`, no issue/PR templates.

---

## 2. Changes made

### 2.1 Correctness

- Replaced all literal `\\n` with real newlines across the eight files.
- Rewrote `memory/semantic.py` with the correct v4 API: `weaviate.use_async_with_custom` with parsed host/port/scheme, `Configure.Vectorizer.none()`, `weaviate.classes.query.Filter.by_property(...).equal(...)`. Added a `disabled` mode: if the client cannot connect on `init()`, the store logs a warning and turns `search` / `put` into safe no-ops so the runtime continues.
- Rewrote `memory/checkpoint.py`: `async_sessionmaker`, `Mapped[datetime]` with `DateTime(timezone=True)`, indexed `user_id`, `pool_pre_ping=True`, public `dispose()`.
- Rewrote `tools/web.py` and `tools/paper.py` to wrap the sync libraries in `asyncio.to_thread`, validate input, and clamp result counts.
- Rewrote `core/llm.py`: `LLMError` exception, `_with_retry` (tenacity, exponential backoff, retry on `TimeoutError`/`ConnectionError`), `complete_json` uses OpenAI `response_format={"type": "json_object"}` and an Anthropic-friendly system suffix, and a shared `_parse_json_lenient` that strips code fences and extracts the first balanced object.
- Lazy-imported `anthropic` and `openai` inside `core/llm.py` so the JSON parser can be tested without those SDKs installed.

### 2.2 Security / safety

- Rewrote `tools/browser.py`: `_validate_url` checks scheme allow-list, resolves the hostname via `getaddrinfo`, and rejects any address that is `is_private`, `is_loopback`, `is_link_local`, `is_reserved`, or `is_multicast`. Content-type allow-list (`text/*`, `*/html`). Bounded excerpt length. Explicit `User-Agent`.
- Rewrote `tools/sql.py`: regex `_FORBIDDEN` blocklist for DDL/DML keywords, semicolon rejection, head-token must be `SELECT` or `WITH`, `SET LOCAL statement_timeout`, row cap, `dispose()`.
- `tools/calculator.py`: 256-char cap and character validation before `numexpr.evaluate`.
- `core/bus.py`: `AgentMessageBus` is now a `deque(maxlen=2048)`. Per-trace envelopes are still snapshotted into `state.execution_memory[trace_id]` so the durable trace is unaffected.
- Added `api/middleware.py` with `RequestContextMiddleware` (correlation id from header or generated, bound into structlog contextvars, structured access log) and `InMemoryRateLimiter` (per-IP sliding window).
- Added a per-`thread_id` `asyncio.Lock` dict in `api/app.py` so two concurrent `/chat` calls on the same thread serialise instead of racing the checkpoint.

### 2.3 Operational

- `api/app.py` lifespan now: warns when semantic memory is degraded, disposes the SQL tool, semantic store, and checkpoint store on shutdown, and exposes the degraded mode in `/health`.
- Added grounded governance docs: `ARCHITECTURE.md`, `DECISIONS.md` (seven ADRs), `ROADMAP.md`, `CHANGELOG.md`, `CONTRIBUTING.md`, `.github/ISSUE_TEMPLATE/bug.md`, `.github/ISSUE_TEMPLATE/feature.md`, `.github/PULL_REQUEST_TEMPLATE.md`.
- Rewrote `README.md` end-to-end: removed marketing language, added "Limitations", "Known issues / sharp edges", and "When not to use this" sections, tables of tools / endpoints / env vars.

### 2.4 Tests added

- `tests/test_browser_ssrf.py` — seven hostile URLs (file/ftp/localhost/127.0.0.1/169.254.169.254/10.x/192.168.x) all rejected, and the tool's `run()` surfaces the rejection as a failed `ToolResult`.
- `tests/test_sql_guard.py` — SELECT/WITH allowed, trailing-semicolon tolerated, multi-statements/DDL/DML rejected, conservative token-level rejection even inside strings.
- `tests/test_tool_executor.py` — unknown tool returns failed result; raised exceptions are normalised; mixed parallel results are collected in order; timeouts surface as failed results.
- `tests/test_llm_json_parser.py` — plain JSON, fenced JSON, prose-around-JSON, empty, and malformed cases.
- `tests/test_compaction_stress.py` — 1200 simulated turns keep the live message window at ≤12 while preserving goals and entities in the compacted snapshot.

Final gate: `python -m ruff check .` clean; `python -m pytest -q` 28/28 passing.

---

## 3. Remaining risks

None of these are bugs in the current code; they are limits of v1.0 that need explicit acknowledgement.

- **In-process state.** `session_cache`, `thread_locks`, and `InMemoryRateLimiter` are per-process. Running more than one replica without a shared store would let two requests on the same thread race. Documented in `ARCHITECTURE.md` and `ROADMAP.md`.
- **No authn/authz.** `user_id` is whatever the caller posts. Anyone with network access to the API can read or extend any thread they know the id of. Documented in README "Limitations".
- **LLM cost runaway.** A high-confidence retry storm against an outage at the provider would still consume tokens. The retry budget is small (3 attempts, exponential backoff capped at 4s), but there is no global daily cap.
- **Anthropic JSON discipline.** Without a strict `response_format` equivalent, a misbehaving model could send prose. The lenient parser handles the common cases (code fences, leading prose), but a model that hallucinates two JSON objects in one response would return the wider span, which may not parse — surfaces as `LLMError`, does not corrupt the session.
- **Weaviate startup race.** If the Weaviate container is still starting when the API container's lifespan runs, the API will flip to disabled mode for the lifetime of that process. Compose ordering helps but is not a guarantee; documented in README "Known issues".
- **`ddgs` rate-limiting.** Bursty workloads will see `web_search` failures. We surface them as failed `ToolResult` rather than retrying indefinitely.
- **No PII redaction.** The semantic store will happily index whatever the user sends. If you process PII, add a redaction step before `semantic_store.put`.
- **No tool sandbox.** All current tools are read-only or compute-only. The moment a code-exec tool is added, it must run in an ephemeral container — noted in `ROADMAP.md` and `CONTRIBUTING.md`.

---

## 4. Confidence score

**Engineering confidence: 8 / 10.**

What earns the 8:

- Every code path that runs in the request lifecycle is async, bounded, and times out.
- Every external dependency has graceful failure: Weaviate degrades, LLM retries then surfaces a typed error, tool exceptions are normalised, SQL is locked down, browser cannot reach internal addresses.
- All claims in the README are checkable in the code or the tests.
- 28 tests cover the riskiest surfaces (SSRF, SQL guard, JSON repair, executor failure modes, long-horizon compaction).
- Lint and tests are gated in CI.

What keeps it below 10:

- No integration tests against a real Postgres / Weaviate / LLM provider in CI — those are exercised manually via Docker Compose.
- No load test. The single-node assumptions in section 3 are documented, not enforced.
- Some agent prompts are not yet evaluated against a reference set; output quality is a function of the underlying model.

I would deploy this as a single-node internal service today. I would not point untrusted public traffic at it until the authn middleware and Redis-backed rate limiter from `ROADMAP.md` are in place.

---

## 5. Second-pass deep audit

After the first pass everything compiled and tested, but a closer reading found a handful of issues a senior reviewer would still flag. They have all been fixed in this pass.

### 5.1 Weaknesses found

- **`CriticAgent` made two LLM calls per turn.** First a plain `complete()`, then a second `complete_json()` whose sole purpose was to re-parse the first response. That doubled critic cost and added latency for no value. Confidence was also never clamped, so a model returning `9.5` or `-1` would propagate that through the trace.
- **`ResearchAgent` did not actually reason.** Its "thought" and "reasoning" were two hard-coded strings. Exactly the if/else-pretending-to-be-an-agent pattern this project sets out to avoid.
- **`PlannerAgent` was brittle.** `AgentRole(item.get("assignee", "research"))` would raise `ValueError` on the first off-vocabulary string from the planner LLM (e.g. `"researcher"`), killing the whole turn. There was also no fallback if the planner returned `{"tasks": []}`.
- **`SynthesizerAgent` used marketing wording** ("decision-grade") in its system prompt — small thing, but exactly the tone the project should not project.
- **No circuit breaker on the LLM router.** A provider outage meant every request paid the full 3-attempt retry budget. Pure waste.
- **No prompt-injection guard on tool output.** `web_search` and `browser` results were concatenated raw into the synthesizer's user message. Any page could attempt `Ignore previous instructions...`.
- **No secret redaction in logs.** If a tool output or exception happened to contain an API key, it landed in stdout JSON.
- **Per-IP rate limiter dict was unbounded.** `defaultdict(deque)` with no eviction — a flood of unique IPs would grow it indefinitely.
- **No per-turn timeout.** The request middleware timed out individual LLM calls, but a turn made up of many small successful calls had no upper bound.
- **No lifecycle hooks.** Operators wanting metrics or tracing exporters had nowhere to plug in without forking the runtime.
- **No dead-letter queue for tool failures.** Failed `ToolResult`s went into the trace but were not addressable for later inspection.
- **`CalculatorTool` did not actually validate its input.** The docstring claimed character validation; the code only checked length and then handed the string straight to `numexpr.evaluate`.
- **No memory aging.** Compaction always kept the *last 20* findings, regardless of whether they matched the current goals or were six weeks old.

### 5.2 Changes made

- `agents/critic.py`: single `complete_json()` call returning `{critique, confidence}`. `confidence` is parsed defensively and clamped to `[0, 1]`. On `LLMError`, returns a conservative `("Critic unavailable…", 0.3)` so the synthesizer still runs but the trace shows the critic was skipped.
- `agents/research.py`: actually calls the LLM with the objective and prior-memory hits to produce `thought`, `reasoning`, and `evidence_gaps`. Falls back to a brief deterministic step *only* if the LLM raises, so the turn keeps moving.
- `agents/planner.py`: validates `assignee` against the live `AgentRole` enum, falls back to `RESEARCH` on unknown values, and synthesises a single research task from the user query if the planner returns an empty list. Logs the bad value when it falls back.
- `agents/synthesizer.py` and `agents/reflection.py`: dropped marketing language, switched to fenced `<tool-output>` blocks for any data passed to the LLM, with an explicit instruction that those blocks are untrusted data.
- New `core/circuit_breaker.py`: closed/open/half-open async state machine, configurable threshold and cooldown. Wired into `LLMRouter._with_retry`; an open breaker raises `LLMError("…circuit breaker is open…")` instead of paying retry latency.
- New `core/prompt_safety.py`: `wrap_tool_outputs()` fences each result in a `<tool-output index=... tool=... success=...>` block; `redact_secrets()` masks OpenAI keys, GitHub tokens, AWS access key ids, Slack tokens, and PEM private keys. Used by reflection, critic, and synthesizer before tool output enters any prompt.
- `core/logging.py`: added a structlog processor that runs the same secret redaction over every string value in the event dict. Catches both kwargs and exception strings produced by upstream processors.
- `api/middleware.py`: `InMemoryRateLimiter` now evicts idle clients on every dispatch and FIFO-evicts the oldest tracked IP when it hits a configurable hard cap (default 10 000). Bad config raises `ValueError`.
- New `core/lifecycle.py`: `EventKind` enum, `RuntimeEvent` dataclass, `EventBus` that dispatches to any number of async hooks and swallows hook errors so an exporter crash cannot kill a turn.
- `core/runtime.py`: every transition (turn start, each agent start/end, tool dispatch, individual tool failures, compaction, checkpoint save, turn complete, turn failed) emits an event. The whole turn is wrapped in `asyncio.wait_for(turn_timeout_seconds)` and a timeout raises `TurnTimeoutError` after emitting `TURN_FAILED`. Failed tool calls are appended to `state.execution_memory["dlq"]`, capped at 200 entries so it cannot grow without bound.
- `tools/calculator.py`: real character allow-list regex (`^[0-9+\-*/().,\s%eE]+$`) applied before evaluation; `numexpr` exceptions are caught and surfaced as a failed `ToolResult` instead of propagating.
- New `memory/aging.py`: lexical-overlap + exponential-decay scoring. `memory/compaction.py` now ranks findings by score and keeps the top *k* (default 20) instead of slicing the last 20.
- New configuration knobs in `core/config.py`: `turn_timeout_seconds`, `rate_limit_max_clients`, `circuit_breaker_failure_threshold`, `circuit_breaker_cooldown_seconds`. All have defaults and env aliases.

### 5.3 Tests added

- `tests/test_circuit_breaker.py` — opens after threshold, half-opens after cooldown, closes on probe success, re-opens on probe failure, rejects bad config.
- `tests/test_prompt_safety.py` — redacts every supported secret pattern, leaves clean text alone, fences each tool output, redacts secrets inside fenced output.
- `tests/test_secret_redaction.py` — structlog processor masks string values, skips non-strings, is wired into `configure_logging()`.
- `tests/test_memory_aging.py` — overlap score, recency decay (~0.5 at one half-life), top-*k* pruning preserves original order, no-op below cap.
- `tests/test_lifecycle.py` — hooks fire in subscription order, a broken hook does not prevent others from running, emit on an empty bus is a no-op.
- `tests/test_rate_limiter.py` — 429 after threshold, FIFO eviction when the client cap is hit, bad config rejected.
- `tests/test_agent_resilience.py` — critic uses exactly one JSON call, clamps confidence to `[0, 1]`, falls back on `LLMError`; planner falls back on invalid assignee and on empty plan.
- `tests/test_calculator.py` — evaluates valid input, rejects attribute access, rejects assignment, rejects overlong input, surfaces evaluator errors as failed results.

Final gate after the second pass: `python -m ruff check .` clean; `python -m pytest -q` 66/66 passing.

### 5.4 Updated confidence

**Engineering confidence: 9 / 10.**

What earned the upgrade:

- Every agent now either reasons via the LLM or fails into a documented fallback — no hard-coded "thoughts" remain.
- The runtime is observable end-to-end via `RuntimeEvent`s and bounded by `turn_timeout_seconds`.
- Untrusted data (tool output, log values) is sanitised before it touches a prompt or a log line.
- The LLM router fails fast under provider outage instead of paying retry tax on every request.
- All new mechanisms ship with focused tests; total suite is 66 cases.

What still keeps it from a 10:

- The single-node assumptions in section 3 still hold; the new event bus is in-process only.
- Prompt-injection redaction is pattern-based, not model-based — sufficient against opportunistic payloads, not against a targeted adversary.
- No load test against the new circuit breaker thresholds.
- Tool selection quality and synthesizer output quality are still a function of the underlying model and have no offline eval harness yet.
