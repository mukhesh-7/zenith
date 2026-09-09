"""Polling one source: fetch, judge, deduplicate, persist.

Fault isolation is this module's core operational property. `poll_all` never lets one
connector's failure reach another, and a failure is *recorded* rather than raised,
because a connector that has silently returned zero items for a week is the defect this
platform is most likely to have and least likely to notice.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime

from zenith.modules.discovery.application.ports import (
    ConnectorStatusRepository,
    DiscoveryUnitOfWork,
    SourceConnector,
    UnitOfWorkFactory,
)
from zenith.modules.discovery.domain import dedup
from zenith.modules.discovery.domain.discovered import DiscoveredItem
from zenith.modules.discovery.domain.entities import Announcement, DedupStatus, Release
from zenith.modules.discovery.domain.significance import Significance, classify
from zenith.shared.kernel.clock import Clock
from zenith.shared.kernel.errors import FailureClass, ZenithError
from zenith.shared.observability.context import correlation_scope, get_correlation_id
from zenith.shared.observability.logging import get_logger

_log = get_logger(__name__)

DEFAULT_PAGE_SIZE = 100


@dataclass(frozen=True, slots=True)
class PollOutcome:
    """What one poll cycle did. Returned rather than logged-and-forgotten so the caller
    can act on it and the operator surface can display it."""

    source_id: str
    items_seen: int = 0
    announcements_new: int = 0
    announcements_seen_before: int = 0
    releases_opened: int = 0
    releases_corroborated: int = 0
    filtered_out: int = 0
    error_class: str | None = None
    error_detail: str | None = None
    accepted: tuple[DiscoveredItem, ...] = field(default_factory=tuple)

    @property
    def ok(self) -> bool:
        return self.error_class is None

    @property
    def summary(self) -> str:
        if not self.ok:
            return f"{self.source_id}: failed ({self.error_class})"
        return (
            f"{self.source_id}: {self.items_seen} seen, "
            f"{self.announcements_new} new, {self.filtered_out} filtered"
        )


class PollSource:
    """One poll cycle for one connector."""

    def __init__(
        self,
        *,
        unit_of_work: UnitOfWorkFactory,
        status: ConnectorStatusRepository,
        clock: Clock,
    ) -> None:
        self._unit_of_work = unit_of_work
        # Status commits in its own transaction, deliberately: a run that failed and
        # rolled back its ingest still happened, and that fact must survive.
        self._status = status
        self._clock = clock

    async def __call__(
        self, connector: SourceConnector, *, limit: int = DEFAULT_PAGE_SIZE
    ) -> PollOutcome:
        descriptor = connector.descriptor
        started_at = self._clock.now()

        with correlation_scope() as correlation_id:
            try:
                items = await connector.poll(limit=limit)
            except ZenithError as exc:
                return await self._record_failure(
                    descriptor.source_id, started_at, exc.failure_class.value, exc.message
                )
            except Exception as exc:  # noqa: BLE001
                # A connector is third-party-shaped code parsing someone else's JSON.
                # An unclassified crash in one must not stop the cycle for the others.
                return await self._record_failure(
                    descriptor.source_id,
                    started_at,
                    FailureClass.PERMANENT.value,
                    f"{type(exc).__name__}: {exc}",
                )

            async with self._unit_of_work() as uow:
                outcome = await self._ingest(uow, connector, items, correlation_id=correlation_id)

        await self._status.record_run(
            source_id=descriptor.source_id,
            started_at=started_at,
            finished_at=self._clock.now(),
            items_yielded=outcome.items_seen,
            error_class=None,
            error_detail=None,
        )
        _log.info("discovery.poll.complete", **_fields(outcome))
        return outcome

    async def _ingest(
        self,
        uow: DiscoveryUnitOfWork,
        connector: SourceConnector,
        items: Sequence[DiscoveredItem],
        *,
        correlation_id: str,
    ) -> PollOutcome:
        descriptor = connector.descriptor
        new = seen = opened = corroborated = filtered = 0
        accepted: list[DiscoveredItem] = []

        for item in items:
            if not item.capture_ref:
                # ADR-0013: no parser reads a network response directly. An item with no
                # capture cannot be traced to bytes, so it is refused, not stored.
                _log.warning(
                    "discovery.item.uncaptured",
                    source=descriptor.source_id,
                    external_id=item.external_id,
                )
                continue

            verdict = classify(item.signals)
            identity = f"{descriptor.source_id}:{item.external_id}"

            if await uow.announcements.find_by_identity(identity) is not None:
                seen += 1
                continue

            now = self._clock.now()
            key = dedup.dedup_key_for_repository(item.owner, item.repo_name)
            announcement = Announcement(
                source_id=descriptor.source_id,
                external_id=item.external_id,
                url=item.url,
                title=item.title,
                trust_tier=descriptor.trust_tier,
                observed_at=now,
                recorded_at=now,
                content_hash=item.payload_hash,
                capture_ref=item.capture_ref,
                event_time=item.event_time,
                significance=verdict.significance,
                significance_score=verdict.score,
                significance_reasons=verdict.reasons,
                is_derivative=verdict.is_derivative,
            ).resolved_to(key, status=DedupStatus.UNRESOLVED)

            await uow.announcements.add(announcement)
            new += 1

            if verdict.significance is Significance.NOISE:
                # Kept as a record with its reasons, but nothing downstream runs on it.
                filtered += 1
                continue

            existing = await uow.releases.find_by_dedup_key(key)
            if existing is None:
                release = Release.from_announcement(
                    announcement.resolved_to(key, status=DedupStatus.PRIMARY),
                    correlation_id=correlation_id,
                )
                await uow.releases.upsert(release)
                opened += 1
            else:
                await uow.releases.upsert(existing.corroborated_by(announcement))
                corroborated += 1

            accepted.append(item)

        return PollOutcome(
            source_id=descriptor.source_id,
            items_seen=len(items),
            announcements_new=new,
            announcements_seen_before=seen,
            releases_opened=opened,
            releases_corroborated=corroborated,
            filtered_out=filtered,
            accepted=tuple(accepted),
        )

    async def _record_failure(
        self, source_id: str, started_at: datetime, error_class: str, detail: str
    ) -> PollOutcome:
        await self._status.record_run(
            source_id=source_id,
            started_at=started_at,
            finished_at=self._clock.now(),
            items_yielded=0,
            error_class=error_class,
            error_detail=detail[:500],
        )
        _log.warning(
            "discovery.poll.failed",
            source=source_id,
            error_class=error_class,
            detail=detail[:200],
            correlation_id=get_correlation_id(),
        )
        return PollOutcome(source_id=source_id, error_class=error_class, error_detail=detail)


def _fields(outcome: PollOutcome) -> dict[str, str | int]:
    return {
        "source": outcome.source_id,
        "items_seen": outcome.items_seen,
        "new": outcome.announcements_new,
        "already_seen": outcome.announcements_seen_before,
        "releases_opened": outcome.releases_opened,
        "corroborated": outcome.releases_corroborated,
        "filtered": outcome.filtered_out,
    }
