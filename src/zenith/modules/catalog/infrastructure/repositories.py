"""Catalog persistence.

Repositories translate between storage rows and domain objects in both directions. The
translation is the point: it is what lets the domain stay ignorant of SQLAlchemy, and
what makes it possible to change the schema without touching a rule.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from zenith.modules.catalog.domain.entities import (
    FieldProvenance,
    Model,
    ModelStage,
    Provider,
    ProviderKind,
)
from zenith.modules.catalog.infrastructure.tables import ModelRow, ProviderRow
from zenith.shared.kernel.clock import Clock
from zenith.shared.kernel.provenance import ExtractionMethod, Provenance, TrustTier


def _provenance_to_json(entry: FieldProvenance) -> dict[str, str | None]:
    return {
        "field": entry.field_name,
        "source_id": entry.provenance.source_id,
        "trust_tier": entry.provenance.trust_tier.value,
        "method": entry.provenance.method.value,
        "retrieved_at": entry.provenance.retrieved_at.isoformat(),
        "capture_ref": entry.provenance.capture_ref,
    }


def _provenance_from_json(raw: dict[str, Any]) -> FieldProvenance | None:
    """A provenance record we cannot parse is dropped rather than guessed at.

    Dropping it degrades the model to "source unknown", which is honest. Inventing a
    plausible source would make an unverifiable claim look verified.
    """
    try:
        return FieldProvenance(
            field_name=str(raw["field"]),
            provenance=Provenance(
                source_id=str(raw["source_id"]),
                trust_tier=TrustTier(raw["trust_tier"]),
                method=ExtractionMethod(raw["method"]),
                retrieved_at=datetime.fromisoformat(str(raw["retrieved_at"])),
                capture_ref=raw.get("capture_ref"),
            ),
        )
    except (KeyError, ValueError, TypeError):
        return None


def provider_to_row(provider: Provider) -> dict[str, Any]:
    return {
        "slug": provider.slug,
        "canonical_name": provider.canonical_name,
        "kind": provider.kind.value,
        "homepage": provider.homepage,
        "huggingface_org": provider.huggingface_org,
        "aliases": sorted(provider.aliases),
        "active": provider.active,
        "first_seen_at": provider.first_seen_at,
    }


def provider_from_row(row: ProviderRow) -> Provider:
    return Provider(
        slug=row.slug,
        canonical_name=row.canonical_name,
        kind=ProviderKind(row.kind),
        homepage=row.homepage,
        huggingface_org=row.huggingface_org,
        aliases=frozenset(row.aliases or ()),
        active=row.active,
        first_seen_at=row.first_seen_at,
    )


def model_to_row(model: Model, *, now: datetime) -> dict[str, Any]:
    return {
        "canonical_id": model.canonical_id,
        "name": model.name,
        "provider_slug": model.provider_slug,
        "stage": model.stage.value,
        "family": model.family,
        "version": model.version,
        "architecture": model.architecture,
        "parameters_total": model.parameters_total,
        "parameters_active": model.parameters_active,
        "context_length": model.context_length,
        "input_modalities": list(model.input_modalities),
        "output_modalities": list(model.output_modalities),
        "licence": model.licence,
        "release_date": model.release_date,
        "huggingface_id": model.huggingface_id,
        "source_url": model.source_url,
        "downloads": model.downloads,
        "likes": model.likes,
        "completeness": model.completeness,
        "field_sources": [_provenance_to_json(entry) for entry in model.field_sources],
        "first_seen_at": now,
        "updated_at": now,
    }


def model_from_row(row: ModelRow) -> Model:
    sources = tuple(
        parsed
        for raw in (row.field_sources or ())
        if (parsed := _provenance_from_json(raw)) is not None
    )
    return Model(
        canonical_id=row.canonical_id,
        name=row.name,
        provider_slug=row.provider_slug,
        stage=ModelStage(row.stage),
        family=row.family,
        version=row.version,
        architecture=row.architecture,
        parameters_total=row.parameters_total,
        parameters_active=row.parameters_active,
        context_length=row.context_length,
        input_modalities=tuple(row.input_modalities or ()),
        output_modalities=tuple(row.output_modalities or ()),
        licence=row.licence,
        release_date=row.release_date,
        huggingface_id=row.huggingface_id,
        source_url=row.source_url,
        downloads=row.downloads,
        likes=row.likes,
        field_sources=sources,
    )


class SqlProviderRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def find_by_slug(self, slug: str) -> Provider | None:
        row = await self._session.get(ProviderRow, slug)
        return provider_from_row(row) if row is not None else None

    async def upsert(self, provider: Provider) -> None:
        values = provider_to_row(provider)
        statement = insert(ProviderRow).values(**values)
        # Upsert rather than select-then-insert: two connectors discovering the same
        # organisation in the same second would otherwise race and one would fail.
        await self._session.execute(
            statement.on_conflict_do_update(
                index_elements=[ProviderRow.slug],
                set_={
                    "canonical_name": statement.excluded.canonical_name,
                    "kind": statement.excluded.kind,
                    "homepage": statement.excluded.homepage,
                    "huggingface_org": statement.excluded.huggingface_org,
                    "aliases": statement.excluded.aliases,
                    "active": statement.excluded.active,
                },
            )
        )

    async def list_all(self) -> Sequence[Provider]:
        result = await self._session.execute(select(ProviderRow).order_by(ProviderRow.slug))
        return [provider_from_row(row) for row in result.scalars()]


class SqlModelRepository:
    def __init__(self, session: AsyncSession, clock: Clock) -> None:
        self._session = session
        self._clock = clock

    async def find_by_canonical_id(self, canonical_id: str) -> Model | None:
        row = await self._session.get(ModelRow, canonical_id)
        return model_from_row(row) if row is not None else None

    async def upsert(self, model: Model) -> None:
        values = model_to_row(model, now=self._clock.now())
        statement = insert(ModelRow).values(**values)
        mutable = {
            key: getattr(statement.excluded, key)
            for key in values
            # first_seen_at is set on insert and never overwritten: it is when *we*
            # first saw the model, which a later poll cannot change.
            if key not in ("canonical_id", "first_seen_at")
        }
        await self._session.execute(
            statement.on_conflict_do_update(index_elements=[ModelRow.canonical_id], set_=mutable)
        )

    async def list_recent(
        self, *, limit: int, offset: int = 0, provider_slug: str | None = None
    ) -> Sequence[Model]:
        statement = (
            select(ModelRow).order_by(ModelRow.first_seen_at.desc()).limit(limit).offset(offset)
        )
        if provider_slug:
            statement = statement.where(ModelRow.provider_slug == provider_slug)
        result = await self._session.execute(statement)
        return [model_from_row(row) for row in result.scalars()]

    async def count(self, *, provider_slug: str | None = None) -> int:
        statement = select(func.count()).select_from(ModelRow)
        if provider_slug:
            statement = statement.where(ModelRow.provider_slug == provider_slug)
        return int((await self._session.execute(statement)).scalar_one())
