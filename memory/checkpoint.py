from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime

from sqlalchemy import JSON, DateTime, String, Text, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from core.state import SessionState


class Base(DeclarativeBase):
    pass


class SessionCheckpointModel(Base):
    __tablename__ = "session_checkpoints"

    thread_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    session_id: Mapped[str] = mapped_column(String(128), nullable=False)
    user_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CheckpointStore:
    def __init__(self, dsn: str):
        self._engine: AsyncEngine = create_async_engine(dsn, future=True, pool_pre_ping=True)
        self._session_factory = async_sessionmaker(self._engine, expire_on_commit=False)

    async def init(self) -> None:
        async with self._engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    async def dispose(self) -> None:
        await self._engine.dispose()

    @asynccontextmanager
    async def session(self) -> AsyncIterator[AsyncSession]:
        async with self._session_factory() as session:
            yield session

    async def save(self, state: SessionState, summary: str) -> None:
        data = state.model_dump(mode="json")
        async with self.session() as session:
            existing = await session.get(SessionCheckpointModel, state.thread_id)
            if existing:
                existing.payload = data
                existing.summary = summary
                existing.updated_at = state.updated_at
            else:
                session.add(
                    SessionCheckpointModel(
                        thread_id=state.thread_id,
                        session_id=state.session_id,
                        user_id=state.user_id,
                        payload=data,
                        summary=summary,
                        updated_at=state.updated_at,
                    )
                )
            await session.commit()

    async def load(self, thread_id: str) -> SessionState | None:
        async with self.session() as session:
            row = await session.get(SessionCheckpointModel, thread_id)
            if row is None:
                return None
            return SessionState.model_validate(row.payload)

    async def list_summaries(self, user_id: str) -> list[dict[str, str]]:
        async with self.session() as session:
            stmt = select(SessionCheckpointModel).where(SessionCheckpointModel.user_id == user_id)
            rows = (await session.execute(stmt)).scalars().all()
            return [
                {
                    "thread_id": row.thread_id,
                    "session_id": row.session_id,
                    "summary": row.summary,
                    "updated_at": row.updated_at.isoformat(),
                }
                for row in rows
            ]
