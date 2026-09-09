"""The protocols the discovery use cases depend on.

Explicit `Protocol`s, not base classes: a port is a contract the application declares
and infrastructure satisfies, and structural typing means a test double is any object
of the right shape — no inheritance, no registration, no container.
"""

from __future__ import annotations

from collections.abc import Sequence
from contextlib import AbstractAsyncContextManager
from datetime import datetime
from typing import Protocol

from zenith.modules.discovery.domain.discovered import DiscoveredItem
from zenith.modules.discovery.domain.entities import Announcement, Release
from zenith.modules.discovery.domain.source import SourceDescriptor


class SourceConnector(Protocol):
    """One source integration. Fetches, captures, parses — in that order."""

    @property
    def descriptor(self) -> SourceDescriptor: ...

    async def poll(self, *, limit: int) -> Sequence[DiscoveredItem]:
        """Fetch a page of candidates.

        Implementations must persist the raw response and set `capture_ref` before
        parsing. A connector raises on transport failure; classification and the
        decision whether to retry belong to the caller, not here.
        """
        ...


class DiscoveryUnitOfWork(Protocol):
    """One transaction spanning the repositories a poll cycle writes to.

    An announcement and the release it opens must commit together. If they did not, a
    crash between the two writes would leave the announcement stored and the release
    missing — and the next poll would find the announcement, conclude it had already
    been handled, and never open the release. The bug would be silent and permanent.
    """

    @property
    def announcements(self) -> AnnouncementRepository: ...

    @property
    def releases(self) -> ReleaseRepository: ...


class UnitOfWorkFactory(Protocol):
    def __call__(self) -> AbstractAsyncContextManager[DiscoveryUnitOfWork]: ...


class AnnouncementRepository(Protocol):
    async def find_by_identity(self, identity: str) -> Announcement | None: ...

    async def add(self, announcement: Announcement) -> None: ...

    async def list_recent(self, *, limit: int, offset: int = 0) -> Sequence[Announcement]: ...

    async def count(self) -> int: ...


class ReleaseRepository(Protocol):
    async def find_by_dedup_key(self, dedup_key: str) -> Release | None: ...

    async def upsert(self, release: Release) -> None: ...

    async def list_recent(self, *, limit: int, offset: int = 0) -> Sequence[Release]: ...

    async def count(self) -> int: ...


class ConnectorStatusRepository(Protocol):
    """Silent failure is this platform's most likely invisible defect: a source changes
    shape, the connector returns zero items forever, and nothing errors. Status is what
    makes that silence detectable."""

    async def record_run(
        self,
        *,
        source_id: str,
        started_at: datetime,
        finished_at: datetime,
        items_yielded: int,
        error_class: str | None,
        error_detail: str | None,
    ) -> None: ...

    async def snapshot(self) -> Sequence[ConnectorRun]: ...


class ConnectorRun(Protocol):
    """The read model of one connector's operational state."""

    @property
    def source_id(self) -> str: ...
    @property
    def last_run_at(self) -> datetime | None: ...
    @property
    def last_success_at(self) -> datetime | None: ...
    @property
    def consecutive_failures(self) -> int: ...
    @property
    def items_last_run(self) -> int: ...
    @property
    def last_error_class(self) -> str | None: ...
