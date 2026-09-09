"""Discovery storage tables.

Append-only where the domain says so: an announcement is written once and only its
dedup status changes afterwards. Nothing here is ever hard-deleted (rule 5).
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from zenith.platform.db.base import Base


class AnnouncementRow(Base):
    """Append-only. Written once; only `dedup_status` and `dedup_key` are ever updated."""

    __tablename__ = "announcements"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source_id: Mapped[str] = mapped_column(String(80), nullable=False)
    external_id: Mapped[str] = mapped_column(String(320), nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    trust_tier: Mapped[str] = mapped_column(String(8), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    event_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    capture_ref: Mapped[str | None] = mapped_column(Text)
    significance: Mapped[str] = mapped_column(String(16), nullable=False)
    significance_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    significance_reasons: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    is_derivative: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    dedup_status: Mapped[str] = mapped_column(String(16), nullable=False, default="unresolved")
    dedup_key: Mapped[str | None] = mapped_column(String(320))

    __table_args__ = (
        # The idempotency guarantee: re-polling a source cannot duplicate a row, even if
        # two workers race on the same page.
        UniqueConstraint("source_id", "external_id", name="uq_announcements_source_external"),
        Index("ix_announcements_observed_at", "observed_at"),
        Index("ix_announcements_dedup_key", "dedup_key"),
        Index("ix_announcements_significance", "significance"),
    )


class ReleaseRow(Base):
    __tablename__ = "releases"

    dedup_key: Mapped[str] = mapped_column(String(320), primary_key=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    first_detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    stage: Mapped[str] = mapped_column(String(16), nullable=False, default="candidate")
    model_canonical_id: Mapped[str | None] = mapped_column(String(320))
    announcement_identities: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    corroborations: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    significance: Mapped[str] = mapped_column(String(16), nullable=False)
    correlation_id: Mapped[str | None] = mapped_column(String(64))
    sources: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)

    __table_args__ = (
        Index("ix_releases_first_detected_at", "first_detected_at"),
        Index("ix_releases_stage", "stage"),
    )


class ConnectorStatusRow(Base):
    """Why this is a table and not a log line: a connector that silently returns zero
    items forever raises no error. Persisted status is what makes that silence
    detectable, and detectable silence is the mitigation for risk AR-03."""

    __tablename__ = "connector_status"

    source_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_class: Mapped[str | None] = mapped_column(String(32))
    last_error_detail: Mapped[str | None] = mapped_column(Text)
    consecutive_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    items_last_run: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_runs: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_duration_ms: Mapped[int | None] = mapped_column(Integer)
