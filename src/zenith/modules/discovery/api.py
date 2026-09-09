"""The discovery module's public surface.

Everything outside this module imports from here and nowhere else. The point is not
ceremony: it is that the module's internals can be rewritten — and Phases 4 and 5 will
rewrite them — without touching a caller.
"""

from __future__ import annotations

from collections.abc import Sequence

from zenith.modules.discovery.application.poll import DEFAULT_PAGE_SIZE, PollOutcome, PollSource
from zenith.modules.discovery.application.ports import (
    ConnectorRun,
    ConnectorStatusRepository,
    SourceConnector,
    UnitOfWorkFactory,
)
from zenith.modules.discovery.domain.discovered import DiscoveredItem
from zenith.modules.discovery.domain.entities import (
    Announcement,
    DedupStatus,
    Release,
    ReleaseStage,
)
from zenith.modules.discovery.domain.significance import (
    Significance,
    SignificanceVerdict,
)
from zenith.modules.discovery.domain.significance import (
    classify as classify_signals,
)
from zenith.modules.discovery.domain.source import SourceDescriptor
from zenith.shared.observability.logging import get_logger

__all__ = [
    "Announcement",
    "ConnectorRun",
    "DedupStatus",
    "DiscoveredItem",
    "DiscoveryService",
    "PollOutcome",
    "Release",
    "ReleaseStage",
    "Significance",
    "SignificanceVerdict",
    "SourceDescriptor",
    "classify_signals",
]

_log = get_logger(__name__)


class DiscoveryService:
    """ "Did something new appear?" — the module, as one object."""

    def __init__(
        self,
        *,
        connectors: Sequence[SourceConnector],
        unit_of_work: UnitOfWorkFactory,
        status: ConnectorStatusRepository,
        poll: PollSource,
    ) -> None:
        self._connectors = {connector.descriptor.source_id: connector for connector in connectors}
        self._unit_of_work = unit_of_work
        self._status = status
        self._poll = poll

    def sources(self) -> tuple[SourceDescriptor, ...]:
        return tuple(connector.descriptor for connector in self._connectors.values())

    def egress_domains(self) -> frozenset[str]:
        """The allowlist, assembled from what connectors declare.

        The fetcher is built from this, so a connector can only reach a host it declared
        — which makes "no bare HTTP" enforceable rather than aspirational.
        """
        return frozenset(
            connector.descriptor.egress_domain for connector in self._connectors.values()
        )

    async def poll_source(self, source_id: str, *, limit: int = DEFAULT_PAGE_SIZE) -> PollOutcome:
        connector = self._connectors.get(source_id)
        if connector is None:
            known = ", ".join(sorted(self._connectors)) or "none registered"
            msg = f"unknown source {source_id!r}; known sources: {known}"
            raise KeyError(msg)
        return await self._poll(connector, limit=limit)

    async def poll_all(self, *, limit: int = DEFAULT_PAGE_SIZE) -> tuple[PollOutcome, ...]:
        """Every enabled source, in sequence, each isolated from the others.

        Sequential rather than concurrent on purpose: politeness toward sources is worth
        more here than wall-clock time, and one connector saturating the pool would be a
        failure mode invented for no benefit.
        """
        outcomes: list[PollOutcome] = []
        for connector in self._connectors.values():
            if not connector.descriptor.enabled:
                continue
            outcomes.append(await self._poll(connector, limit=limit))
        return tuple(outcomes)

    async def recent_releases(self, *, limit: int = 50, offset: int = 0) -> Sequence[Release]:
        async with self._unit_of_work() as uow:
            return await uow.releases.list_recent(limit=limit, offset=offset)

    async def recent_announcements(
        self, *, limit: int = 50, offset: int = 0
    ) -> Sequence[Announcement]:
        async with self._unit_of_work() as uow:
            return await uow.announcements.list_recent(limit=limit, offset=offset)

    async def counts(self) -> tuple[int, int]:
        """(announcements, releases) — the two numbers that say whether this works."""
        async with self._unit_of_work() as uow:
            return await uow.announcements.count(), await uow.releases.count()

    async def connector_status(self) -> Sequence[ConnectorRun]:
        return await self._status.snapshot()
