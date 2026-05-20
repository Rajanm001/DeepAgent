# Roadmap

## Near term

- Streaming `/chat` responses (server-sent events) — synthesizer output is the obvious first chunk to stream.
- Replace in-memory rate limiter with Redis token bucket for multi-node deployments.
- Add an `/admin/sessions/{thread_id}` endpoint for inspection and manual eviction.
- Per-tool circuit breaker (consecutive-failure trip + cool-off) on top of the existing retries.

## Mid term

- Pluggable embedding provider (currently hard-coded to OpenAI `text-embedding-3-small`).
- Optional pgvector backend behind the same `SemanticMemoryStore` interface for deployments that don't want Weaviate.
- LangSmith / OpenTelemetry exporter for traces (the data model is already there; only the exporter is missing).
- Real-tenant authn/authz middleware (the current `user_id` is a bare string; treat it as untrusted).

## Far term

- Cross-thread "global" semantic memory tier with explicit user opt-in.
- Tool sandboxing for shell-like tools (currently we only have read-only tools; if/when a code-exec tool is added, it must run in an ephemeral container).
- Multi-region checkpoint replication for disaster recovery.
