"""Catalog storage tables.

Storage records, not domain objects. The domain layer never sees these — it imports
nothing, and an ORM entity leaking upward is the most common way a clean architecture
quietly stops being one. `repositories.py` translates in both directions.
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from zenith.platform.db.base import Base


class ProviderRow(Base):
    __tablename__ = "providers"

    slug: Mapped[str] = mapped_column(String(160), primary_key=True)
    canonical_name: Mapped[str] = mapped_column(String(255), nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False, default="unknown")
    homepage: Mapped[str | None] = mapped_column(Text)
    huggingface_org: Mapped[str | None] = mapped_column(String(160))
    aliases: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    first_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ModelRow(Base):
    __tablename__ = "models"

    canonical_id: Mapped[str] = mapped_column(String(320), primary_key=True)
    name: Mapped[str] = mapped_column(String(320), nullable=False)
    provider_slug: Mapped[str] = mapped_column(
        String(160), ForeignKey("providers.slug"), nullable=False
    )
    stage: Mapped[str] = mapped_column(String(32), nullable=False, default="discovered")
    family: Mapped[str | None] = mapped_column(String(160))
    version: Mapped[str | None] = mapped_column(String(64))
    architecture: Mapped[str | None] = mapped_column(String(160))
    # BigInteger, not Integer: a trillion-parameter model overflows int4 (about 2.1
    # billion), and that would surface as a write error on the first such release.
    parameters_total: Mapped[int | None] = mapped_column(BigInteger)
    parameters_active: Mapped[int | None] = mapped_column(BigInteger)
    context_length: Mapped[int | None] = mapped_column(Integer)
    input_modalities: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    output_modalities: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    licence: Mapped[str | None] = mapped_column(String(120))
    release_date: Mapped[date | None] = mapped_column(Date)
    huggingface_id: Mapped[str | None] = mapped_column(String(320))
    source_url: Mapped[str | None] = mapped_column(Text)
    downloads: Mapped[int | None] = mapped_column(BigInteger)
    likes: Mapped[int | None] = mapped_column(Integer)
    completeness: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    field_sources: Mapped[list[dict[str, str]]] = mapped_column(JSONB, nullable=False, default=list)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        Index("ix_models_provider_slug", "provider_slug"),
        Index("ix_models_first_seen_at", "first_seen_at"),
        Index("ix_models_completeness", "completeness"),
    )
