from __future__ import annotations

import asyncio
from collections import defaultdict
from contextlib import asynccontextmanager

import structlog
from anthropic import AsyncAnthropic
from fastapi import FastAPI, HTTPException
from openai import AsyncOpenAI

from api.middleware import InMemoryRateLimiter, RequestContextMiddleware
from api.schemas import ChatRequest, ChatResponse, MemoryRequest, SessionRequest, TraceRequest
from core.config import settings
from core.harness import HarnessContext
from core.llm import LLMConfig, LLMRouter
from core.logging import configure_logging
from core.runtime import DeepResearchRuntime
from core.state import SessionState
from core.tooling import ToolExecutor
from memory.checkpoint import CheckpointStore
from memory.compaction import ContextCompactor
from memory.semantic import SemanticMemoryStore
from tools.browser import BrowserTool
from tools.calculator import CalculatorTool
from tools.knowledge_graph import KnowledgeGraphTool
from tools.memory import MemorySearchTool
from tools.paper import PaperSearchTool
from tools.sql import SQLTool
from tools.summarization import SummarizationTool
from tools.web import WebSearchTool

log = structlog.get_logger(__name__)

session_cache: dict[str, SessionState] = {}
thread_locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()

    openai_client = AsyncOpenAI(api_key=settings.openai_api_key or "missing")
    anthropic_client = AsyncAnthropic(api_key=settings.anthropic_api_key or "missing")

    llm = LLMRouter(
        LLMConfig(
            provider=settings.llm_provider,
            model=settings.llm_model,
            circuit_breaker_failure_threshold=settings.circuit_breaker_failure_threshold,
            circuit_breaker_cooldown_seconds=settings.circuit_breaker_cooldown_seconds,
        ),
        openai_client=openai_client,
        anthropic_client=anthropic_client,
    )

    checkpoint_store = CheckpointStore(settings.postgres_dsn)
    await checkpoint_store.init()

    semantic_store = SemanticMemoryStore(
        weaviate_url=settings.weaviate_url,
        weaviate_api_key=settings.weaviate_api_key,
        openai_client=openai_client,
    )
    await semantic_store.init()
    if semantic_store.disabled:
        log.warning("semantic_memory_running_in_degraded_mode")

    sql_tool = SQLTool(settings.postgres_dsn)
    tools = {
        "web_search": WebSearchTool(),
        "paper_search": PaperSearchTool(),
        "memory_search": MemorySearchTool(semantic_store),
        "sql": sql_tool,
        "calculator": CalculatorTool(),
        "summarization": SummarizationTool(llm),
        "knowledge_graph": KnowledgeGraphTool(),
        "browser": BrowserTool(),
    }

    executor = ToolExecutor(
        tools=tools,
        max_parallel=settings.max_parallel_tools,
        timeout_seconds=settings.request_timeout_seconds,
    )

    app.state.runtime = DeepResearchRuntime(
        HarnessContext(
            llm=llm,
            tool_executor=executor,
            checkpoint_store=checkpoint_store,
            semantic_store=semantic_store,
            compactor=ContextCompactor(trigger_turns=settings.compaction_trigger_turns),
            turn_timeout_seconds=settings.turn_timeout_seconds,
        )
    )
    app.state.checkpoint_store = checkpoint_store
    app.state.semantic_store = semantic_store
    app.state.sql_tool = sql_tool

    try:
        yield
    finally:
        await semantic_store.close()
        await sql_tool.dispose()
        await checkpoint_store.dispose()


app = FastAPI(title="DeepResearch-X API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    InMemoryRateLimiter,
    max_per_minute=settings.rate_limit_per_minute,
    max_clients=settings.rate_limit_max_clients,
)
app.add_middleware(RequestContextMiddleware)


async def _resolve_session(thread_id: str | None, user_id: str) -> SessionState:
    if thread_id and thread_id in session_cache:
        return session_cache[thread_id]
    if thread_id:
        loaded = await app.state.checkpoint_store.load(thread_id)
        if loaded is None:
            raise HTTPException(status_code=404, detail="Thread not found")
        session_cache[thread_id] = loaded
        return loaded
    state = SessionState(user_id=user_id)
    session_cache[state.thread_id] = state
    return state


@app.get("/health")
async def health() -> dict[str, str]:
    semantic = app.state.semantic_store
    return {
        "status": "ok",
        "service": settings.app_name,
        "semantic_memory": "disabled" if semantic.disabled else "ready",
    }


@app.post("/session")
async def create_or_resume_session(payload: SessionRequest) -> dict:
    if payload.thread_id:
        state = await _resolve_session(payload.thread_id, payload.user_id)
        return state.model_dump(mode="json")

    state = SessionState(user_id=payload.user_id)
    session_cache[state.thread_id] = state
    await app.state.checkpoint_store.save(state, summary="Session created")
    return state.model_dump(mode="json")


@app.post("/chat", response_model=ChatResponse)
async def chat(payload: ChatRequest) -> ChatResponse:
    state = await _resolve_session(payload.thread_id, payload.user_id)
    state.user_id = payload.user_id

    structlog.contextvars.bind_contextvars(thread_id=state.thread_id)
    async with thread_locks[state.thread_id]:
        state, answer = await app.state.runtime.run_turn(state=state, user_query=payload.message)
        session_cache[state.thread_id] = state
    return ChatResponse(thread_id=state.thread_id, session_id=state.session_id, answer=answer)


@app.post("/memory")
async def memory_search(payload: MemoryRequest) -> dict:
    hits = await app.state.semantic_store.search(
        thread_id=payload.thread_id,
        query=payload.query,
        limit=payload.limit,
    )
    return {"thread_id": payload.thread_id, "hits": hits}


@app.post("/trace")
async def trace(payload: TraceRequest) -> dict:
    state = session_cache.get(payload.thread_id)
    if state is None:
        state = await app.state.checkpoint_store.load(payload.thread_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Thread not found")

    traces = [t.model_dump(mode="json") for t in state.traces]
    return {"thread_id": payload.thread_id, "count": len(traces), "traces": traces}
