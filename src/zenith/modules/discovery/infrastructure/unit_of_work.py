"""The discovery unit of work.

One session, one transaction, the repositories bound to it. Commit on clean exit,
rollback on any exception — including `CancelledError`, which is why the guard catches
`BaseException` rather than `Exception`: a shutdown mid-poll must not leave a half-
written cycle committed.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from zenith.modules.discovery.infrastructure.repositories import (
    SqlAnnouncementRepository,
    SqlReleaseRepository,
)


class SqlDiscoveryUnitOfWork:
    def __init__(self, session: AsyncSession) -> None:
        self._announcements = SqlAnnouncementRepository(session)
        self._releases = SqlReleaseRepository(session)

    @property
    def announcements(self) -> SqlAnnouncementRepository:
        return self._announcements

    @property
    def releases(self) -> SqlReleaseRepository:
        return self._releases


def discovery_unit_of_work(
    factory: async_sessionmaker[AsyncSession],
) -> Callable[[], AbstractAsyncContextManager[SqlDiscoveryUnitOfWork]]:
    @asynccontextmanager
    async def scope() -> AsyncIterator[SqlDiscoveryUnitOfWork]:
        session = factory()
        try:
            yield SqlDiscoveryUnitOfWork(session)
            await session.commit()
        except BaseException:
            await session.rollback()
            raise
        finally:
            await session.close()

    return scope
