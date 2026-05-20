from __future__ import annotations

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    thread_id: str | None = None
    user_id: str = "anonymous"
    message: str = Field(min_length=1)


class ChatResponse(BaseModel):
    thread_id: str
    session_id: str
    answer: str


class MemoryRequest(BaseModel):
    thread_id: str
    query: str
    limit: int = 8


class TraceRequest(BaseModel):
    thread_id: str


class SessionRequest(BaseModel):
    thread_id: str | None = None
    user_id: str = "anonymous"
