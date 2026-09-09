"""The catalog unit of work. Provider and model commit together."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from zenith.modules.catalog.infrastructure.repositories import (
    SqlModelRepository,
    SqlProviderRepository,
)
from zenith.shared.kernel.clock import Clock


class SqlCatalogUnitOfWork:
    def __init__(self, session: AsyncSession, clock: Clock) -> None:
        self._providers = SqlProviderRepository(session)
        self._models = SqlModelRepository(session, clock)

    @property
    def providers(self) -> SqlProviderRepository:
        return self._providers

    @property
    def models(self) -> SqlModelRepository:
        return self._models


def catalog_unit_of_work(
    factory: async_sessionmaker[AsyncSession],
    clock: Clock,
) -> Callable[[], AbstractAsyncContextManager[SqlCatalogUnitOfWork]]:
    @asynccontextmanager
    async def scope() -> AsyncIterator[SqlCatalogUnitOfWork]:
        session = factory()
        try:
            yield SqlCatalogUnitOfWork(session, clock)
            await session.commit()
        except BaseException:
            await session.rollback()
            raise
        finally:
            await session.close()

    return scope
