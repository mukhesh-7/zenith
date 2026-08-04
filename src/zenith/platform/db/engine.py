"""Async SQLAlchemy engine and session factory."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from zenith.shared.config.sections.database import DatabaseSettings


def create_engine(settings: DatabaseSettings) -> AsyncEngine:
    """`pool_pre_ping` costs one round trip per checkout and removes the whole class of
    "server closed the connection unexpectedly" errors after a database restart.

    The statement timeout is set server-side so it applies to every query, including
    ones written later by someone who did not know the rule.
    """
    return create_async_engine(
        settings.dsn,
        echo=settings.echo,
        pool_size=settings.pool_size,
        max_overflow=settings.pool_max_overflow,
        pool_timeout=settings.pool_timeout_s,
        pool_pre_ping=True,
        pool_recycle=1800,
        connect_args={
            "server_settings": {
                "application_name": "zenith",
                "statement_timeout": str(settings.statement_timeout_ms),
            },
            "timeout": float(settings.pool_timeout_s),
        },
    )


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """`expire_on_commit=False`: repositories hand back mapped objects, and an expiring
    session would issue a surprise query when a caller reads one it already owns."""
    return async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )


@asynccontextmanager
async def session_scope(
    factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    session = factory()
    try:
        yield session
        await session.commit()
    except BaseException:
        await session.rollback()
        raise
    finally:
        await session.close()


async def dispose_engine(engine: AsyncEngine) -> None:
    await engine.dispose()
