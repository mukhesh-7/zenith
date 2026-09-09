"""Discovery persistence."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from zenith.modules.discovery.domain.entities import (
    Announcement,
    DedupStatus,
    Release,
    ReleaseStage,
)
from zenith.modules.discovery.domain.significance import Significance
from zenith.modules.discovery.infrastructure.tables import (
    AnnouncementRow,
    ConnectorStatusRow,
    ReleaseRow,
)
from zenith.platform.db.engine import session_scope
from zenith.shared.kernel.provenance import TrustTier


def announcement_from_row(row: AnnouncementRow) -> Announcement:
    return Announcement(
        source_id=row.source_id,
        external_id=row.external_id,
        url=row.url,
        title=row.title,
        trust_tier=TrustTier(row.trust_tier),
        observed_at=row.observed_at,
        recorded_at=row.recorded_at,
        content_hash=row.content_hash,
        capture_ref=row.capture_ref,
        event_time=row.event_time,
        significance=Significance(row.significance),
        significance_score=row.significance_score,
        significance_reasons=tuple(row.significance_reasons or ()),
        is_derivative=row.is_derivative,
        dedup_status=DedupStatus(row.dedup_status),
        dedup_key=row.dedup_key,
    )


def release_from_row(row: ReleaseRow) -> Release:
    return Release(
        dedup_key=row.dedup_key,
        title=row.title,
        first_detected_at=row.first_detected_at,
        stage=ReleaseStage(row.stage),
        model_canonical_id=row.model_canonical_id,
        announcement_identities=tuple(row.announcement_identities or ()),
        corroborations=row.corroborations,
        significance=Significance(row.significance),
        correlation_id=row.correlation_id,
        sources=frozenset(row.sources or ()),
    )


class SqlAnnouncementRepository:
    """Append-only. There is no `update` and no `delete`, by design — the absence of
    those methods is the invariant, expressed where it cannot be forgotten."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def find_by_identity(self, identity: str) -> Announcement | None:
        source_id, _, external_id = identity.partition(":")
        result = await self._session.execute(
            select(AnnouncementRow).where(
                AnnouncementRow.source_id == source_id,
                AnnouncementRow.external_id == external_id,
            )
        )
        row = result.scalar_one_or_none()
        return announcement_from_row(row) if row is not None else None

    async def add(self, announcement: Announcement) -> None:
        statement = insert(AnnouncementRow).values(
            id=uuid.uuid4(),
            source_id=announcement.source_id,
            external_id=announcement.external_id,
            url=announcement.url,
            title=announcement.title,
            trust_tier=announcement.trust_tier.value,
            observed_at=announcement.observed_at,
            recorded_at=announcement.recorded_at,
            event_time=announcement.event_time,
            content_hash=announcement.content_hash,
            capture_ref=announcement.capture_ref,
            significance=announcement.significance.value,
            significance_score=announcement.significance_score,
            significance_reasons=list(announcement.significance_reasons),
            is_derivative=announcement.is_derivative,
            dedup_status=announcement.dedup_status.value,
            dedup_key=announcement.dedup_key,
        )
        # Nothing to update: an announcement is written once. A conflict means a
        # concurrent poll already stored it, which is success, not an error.
        await self._session.execute(
            statement.on_conflict_do_nothing(
                index_elements=[AnnouncementRow.source_id, AnnouncementRow.external_id]
            )
        )

    async def list_recent(self, *, limit: int, offset: int = 0) -> Sequence[Announcement]:
        result = await self._session.execute(
            select(AnnouncementRow)
            .order_by(AnnouncementRow.observed_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return [announcement_from_row(row) for row in result.scalars()]

    async def count(self) -> int:
        statement = select(func.count()).select_from(AnnouncementRow)
        return int((await self._session.execute(statement)).scalar_one())


class SqlReleaseRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def find_by_dedup_key(self, dedup_key: str) -> Release | None:
        row = await self._session.get(ReleaseRow, dedup_key)
        return release_from_row(row) if row is not None else None

    async def upsert(self, release: Release) -> None:
        values: dict[str, Any] = {
            "dedup_key": release.dedup_key,
            "title": release.title,
            "first_detected_at": release.first_detected_at,
            "stage": release.stage.value,
            "model_canonical_id": release.model_canonical_id,
            "announcement_identities": list(release.announcement_identities),
            "corroborations": release.corroborations,
            "significance": release.significance.value,
            "correlation_id": release.correlation_id,
            "sources": sorted(release.sources),
        }
        statement = insert(ReleaseRow).values(**values)
        await self._session.execute(
            statement.on_conflict_do_update(
                index_elements=[ReleaseRow.dedup_key],
                set_={
                    key: getattr(statement.excluded, key)
                    for key in values
                    # first_detected_at is the earliest sighting and must never move
                    # forward as later corroborations arrive.
                    if key not in ("dedup_key", "first_detected_at")
                },
            )
        )

    async def list_recent(self, *, limit: int, offset: int = 0) -> Sequence[Release]:
        result = await self._session.execute(
            select(ReleaseRow)
            .order_by(ReleaseRow.first_detected_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return [release_from_row(row) for row in result.scalars()]

    async def count(self) -> int:
        statement = select(func.count()).select_from(ReleaseRow)
        return int((await self._session.execute(statement)).scalar_one())


class ConnectorRunRecord:
    """A read model, not an entity: the shape the operator surface displays."""

    __slots__ = (
        "consecutive_failures",
        "items_last_run",
        "last_error_class",
        "last_run_at",
        "last_success_at",
        "source_id",
        "total_runs",
    )

    def __init__(self, row: ConnectorStatusRow) -> None:
        self.source_id = row.source_id
        self.last_run_at = row.last_run_at
        self.last_success_at = row.last_success_at
        self.consecutive_failures = row.consecutive_failures
        self.items_last_run = row.items_last_run
        self.last_error_class = row.last_error_class
        self.total_runs = row.total_runs


class SqlConnectorStatusRepository:
    """Commits in its own transaction, separately from ingest.

    Deliberate: a poll that failed and rolled back its ingest still ran, and the fact
    that it ran and failed is exactly the information an operator needs. Sharing the
    ingest transaction would roll the evidence back along with the data.
    """

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def record_run(
        self,
        *,
        source_id: str,
        started_at: datetime,
        finished_at: datetime,
        items_yielded: int,
        error_class: str | None,
        error_detail: str | None,
    ) -> None:
        duration_ms = int((finished_at - started_at).total_seconds() * 1000)
        succeeded = error_class is None
        async with session_scope(self._session_factory) as session:
            statement = insert(ConnectorStatusRow).values(
                source_id=source_id,
                last_run_at=finished_at,
                last_success_at=finished_at if succeeded else None,
                last_error_class=error_class,
                last_error_detail=error_detail,
                consecutive_failures=0 if succeeded else 1,
                items_last_run=items_yielded,
                total_runs=1,
                last_duration_ms=duration_ms,
            )
            await session.execute(
                statement.on_conflict_do_update(
                    index_elements=[ConnectorStatusRow.source_id],
                    set_={
                        "last_run_at": statement.excluded.last_run_at,
                        # A success stamps the time; a failure keeps the previous one, so
                        # "last succeeded three days ago" stays answerable.
                        "last_success_at": func.coalesce(
                            statement.excluded.last_success_at,
                            ConnectorStatusRow.last_success_at,
                        ),
                        "last_error_class": statement.excluded.last_error_class,
                        "last_error_detail": statement.excluded.last_error_detail,
                        "consecutive_failures": 0
                        if succeeded
                        else ConnectorStatusRow.consecutive_failures + 1,
                        "items_last_run": statement.excluded.items_last_run,
                        "total_runs": ConnectorStatusRow.total_runs + 1,
                        "last_duration_ms": statement.excluded.last_duration_ms,
                    },
                )
            )

    async def snapshot(self) -> Sequence[ConnectorRunRecord]:
        async with session_scope(self._session_factory) as session:
            result = await session.execute(
                select(ConnectorStatusRow).order_by(ConnectorStatusRow.source_id)
            )
            return [ConnectorRunRecord(row) for row in result.scalars()]
