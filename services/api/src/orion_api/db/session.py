"""Database session and connection management."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from orion_api.config import get_settings, normalize_database_url
from orion_api.db.models import Base
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

_engine: AsyncEngine | None = None
_session_maker: async_sessionmaker[AsyncSession] | None = None


def get_engine() -> AsyncEngine:
    """Returns or creates the AsyncEngine."""
    global _engine
    if _engine is None:
        settings = get_settings()
        # Normalize Render/managed postgres:// & postgresql:// URIs to postgresql+asyncpg://
        url = normalize_database_url(settings.database_url)
        if url.startswith("sqlite"):
            _engine = create_async_engine(url, echo=False)
        else:
            _engine = create_async_engine(
                url,
                pool_pre_ping=True,
                echo=False,
            )
    return _engine


def get_session_maker() -> async_sessionmaker[AsyncSession]:
    """Returns or creates the async sessionmaker."""
    global _session_maker
    if _session_maker is None:
        _session_maker = async_sessionmaker(
            bind=get_engine(),
            expire_on_commit=False,
            class_=AsyncSession,
        )
    return _session_maker


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding database session."""
    session_factory = get_session_maker()
    async with session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


@asynccontextmanager
async def get_db_context() -> AsyncGenerator[AsyncSession, None]:
    """Async context manager yielding database session for background workers and CLI tasks."""
    session_factory = get_session_maker()
    async with session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def init_db() -> None:
    """Initializes tables for development/testing."""
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
