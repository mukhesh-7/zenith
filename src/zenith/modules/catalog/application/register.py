"""Turning a draft into a catalogued model.

Two invariants govern everything here:

* **Partial extraction is persisted and flagged, never discarded.** A model whose
  licence and context length are missing is still a model that was released.
* **Validation failures are recorded, never coerced.** If a parameter count does not
  parse, the field stays empty and is re-enriched later; it never becomes a plausible
  number nobody can trace.
"""

from __future__ import annotations

from dataclasses import replace

from zenith.modules.catalog.application.ports import CatalogUnitOfWork, UnitOfWorkFactory
from zenith.modules.catalog.domain import normalisation
from zenith.modules.catalog.domain.draft import ModelDraft
from zenith.modules.catalog.domain.entities import (
    FieldProvenance,
    Model,
    ModelStage,
    Provider,
    slugify,
)
from zenith.shared.kernel.clock import Clock
from zenith.shared.kernel.provenance import ExtractionMethod, Provenance
from zenith.shared.observability.logging import get_logger

_log = get_logger(__name__)


class RegisterModel:
    """Idempotent: registering the same draft twice enriches, never duplicates."""

    def __init__(self, *, unit_of_work: UnitOfWorkFactory, clock: Clock) -> None:
        self._unit_of_work = unit_of_work
        self._clock = clock

    async def __call__(self, draft: ModelDraft) -> Model:
        async with self._unit_of_work() as uow:
            provider = await self._resolve_provider(uow, draft)
            model = self._build(draft)

            existing = await uow.models.find_by_canonical_id(model.canonical_id)
            if existing is not None:
                model = _merge(existing, model)

            await uow.models.upsert(model)
        _log.info(
            "catalog.model.registered",
            canonical_id=model.canonical_id,
            provider=provider.slug,
            completeness=round(model.completeness, 2),
            missing=list(model.missing_fields),
        )
        return model

    async def _resolve_provider(self, uow: CatalogUnitOfWork, draft: ModelDraft) -> Provider:
        slug = slugify(draft.owner)
        existing = await uow.providers.find_by_slug(slug)
        if existing is not None:
            if not existing.answers_to(draft.owner):
                existing = existing.with_alias(draft.owner)
                await uow.providers.upsert(existing)
            return existing

        provider = Provider.from_org(draft.owner, first_seen_at=self._clock.now())
        await uow.providers.upsert(provider)
        return provider

    def _build(self, draft: ModelDraft) -> Model:
        declared = Provenance(
            source_id=draft.source_id,
            trust_tier=draft.trust_tier,
            method=ExtractionMethod.DECLARED,
            retrieved_at=draft.retrieved_at,
            capture_ref=draft.capture_ref,
        )
        derived = replace(declared, method=ExtractionMethod.DERIVED)

        sources: list[FieldProvenance] = []

        parameters = draft.parameters_declared
        if parameters is not None:
            sources.append(FieldProvenance("parameters_total", declared))
        else:
            # A size read out of a repository name is weaker evidence than a declared
            # field, and is recorded as DERIVED so a later pass can prefer a real one.
            parameters = normalisation.parameter_count_from_name(draft.repo_name)
            if parameters is not None:
                sources.append(FieldProvenance("parameters_total", derived))

        licence = normalisation.normalise_licence(draft.licence_raw)
        if licence is not None:
            sources.append(FieldProvenance("licence", declared))

        context_length = normalisation.normalise_context_length(draft.context_length_raw)
        if context_length is not None:
            sources.append(FieldProvenance("context_length", declared))

        if draft.architecture:
            sources.append(FieldProvenance("architecture", declared))
        if draft.release_date is not None:
            sources.append(FieldProvenance("release_date", declared))

        inputs, outputs = normalisation.modalities_from_tags(draft.tags)

        return Model(
            canonical_id=f"{draft.source_id}:{draft.full_name}".lower(),
            name=draft.full_name,
            provider_slug=slugify(draft.owner),
            stage=ModelStage.REGISTERED,
            family=normalisation.family_from_name(draft.repo_name),
            architecture=draft.architecture,
            parameters_total=parameters,
            context_length=context_length,
            input_modalities=inputs,
            output_modalities=outputs,
            licence=licence,
            release_date=draft.release_date,
            huggingface_id=draft.full_name,
            source_url=draft.url,
            downloads=draft.downloads,
            likes=draft.likes,
            field_sources=tuple(sources),
        )


def _merge(existing: Model, incoming: Model) -> Model:
    """Enrich rather than overwrite.

    A later poll that happens to omit a field must not erase a value an earlier one
    established — sources return partial records constantly, and letting the newest
    response win outright means the catalog flickers.
    """
    merged = existing
    for field_name in (
        "family",
        "version",
        "architecture",
        "parameters_total",
        "parameters_active",
        "context_length",
        "licence",
        "release_date",
        "source_url",
        "huggingface_id",
    ):
        incoming_value = getattr(incoming, field_name)
        if incoming_value is not None and getattr(existing, field_name) is None:
            merged = replace(merged, **{field_name: incoming_value})

    # Engagement counters are always the freshest reading, not an enrichment.
    merged = replace(
        merged,
        downloads=incoming.downloads if incoming.downloads is not None else merged.downloads,
        likes=incoming.likes if incoming.likes is not None else merged.likes,
        input_modalities=merged.input_modalities or incoming.input_modalities,
        output_modalities=merged.output_modalities or incoming.output_modalities,
        field_sources=_merged_provenance(existing, incoming),
        stage=ModelStage.ENRICHED if merged.completeness > existing.completeness else merged.stage,
    )
    return merged


def _merged_provenance(existing: Model, incoming: Model) -> tuple[FieldProvenance, ...]:
    """Keep the provenance of whichever record actually supplied each field."""
    by_field = {entry.field_name: entry for entry in existing.field_sources}
    for entry in incoming.field_sources:
        if entry.field_name not in by_field:
            by_field[entry.field_name] = entry
    return tuple(by_field.values())
