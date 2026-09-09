"""Catalog entities: what a provider is, and what a model is.

Pure data and the rules that govern it. No ORM, no pydantic, no I/O — these types are
unit-testable with nothing running, which is the test that tells you the layering is
right.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from enum import StrEnum
from typing import ClassVar

from zenith.shared.kernel.provenance import ExtractionMethod, Provenance

_SLUG_PATTERN = re.compile(r"[^a-z0-9]+")


def slugify(value: str) -> str:
    """A stable key for an organisation name. `"Meta AI"` and `"meta-ai"` collide, as
    intended — that collision is what stops one provider becoming four."""
    return _SLUG_PATTERN.sub("-", value.strip().lower()).strip("-")


class ProviderKind(StrEnum):
    FRONTIER_LAB = "frontier_lab"
    RESEARCH_GROUP = "research_group"
    COMPANY = "company"
    INDIVIDUAL = "individual"
    UNKNOWN = "unknown"


class ModelStage(StrEnum):
    """`discovered → registered → enriched`, and `superseded` from any of them.

    There is no `deleted`. A model that turns out to be a mistake is superseded, because
    a benchmark score recorded against it still happened and deleting the model would
    orphan the observation. → rule 5, nothing is lost.
    """

    DISCOVERED = "discovered"
    REGISTERED = "registered"
    ENRICHED = "enriched"
    SUPERSEDED = "superseded"


@dataclass(frozen=True, slots=True)
class FieldProvenance:
    """One field's audit trail. The Catalog invariant is that every field has one."""

    field_name: str
    provenance: Provenance


@dataclass(frozen=True, slots=True)
class Provider:
    """The organisation publishing a model.

    `slug` is the canonical identity and `aliases` resolve to it. Never deleted, only
    marked inactive: provider-level history is only meaningful if the provider persists.
    """

    slug: str
    canonical_name: str
    kind: ProviderKind = ProviderKind.UNKNOWN
    homepage: str | None = None
    huggingface_org: str | None = None
    aliases: frozenset[str] = field(default_factory=frozenset)
    active: bool = True
    first_seen_at: datetime | None = None

    def __post_init__(self) -> None:
        if not self.slug:
            msg = "a provider needs a canonical slug"
            raise ValueError(msg)

    @classmethod
    def from_org(cls, org: str, *, first_seen_at: datetime | None = None) -> Provider:
        """Build from a bare organisation handle, the only thing most sources give us."""
        return cls(
            slug=slugify(org),
            canonical_name=org,
            huggingface_org=org,
            aliases=frozenset({org.lower()}),
            first_seen_at=first_seen_at,
        )

    def with_alias(self, alias: str) -> Provider:
        return replace(self, aliases=self.aliases | {alias.lower()})

    def answers_to(self, name: str) -> bool:
        candidate = name.strip().lower()
        return candidate == self.slug or candidate in self.aliases


@dataclass(frozen=True, slots=True)
class Model:
    """A specific, versioned model identity belonging to a provider.

    Every optional field is optional because a real source omits it. A model with
    incomplete metadata is persisted and flagged, never dropped — dropping it loses the
    fact that the release happened, which is the one thing we always know.
    """

    canonical_id: str
    name: str
    provider_slug: str
    stage: ModelStage = ModelStage.DISCOVERED
    family: str | None = None
    version: str | None = None
    architecture: str | None = None
    parameters_total: int | None = None
    parameters_active: int | None = None
    context_length: int | None = None
    input_modalities: tuple[str, ...] = ()
    output_modalities: tuple[str, ...] = ()
    licence: str | None = None
    release_date: date | None = None
    huggingface_id: str | None = None
    source_url: str | None = None
    downloads: int | None = None
    likes: int | None = None
    field_sources: tuple[FieldProvenance, ...] = ()

    # The fields that make a model useful to compare. Completeness is measured against
    # these rather than against every attribute, so adding an exotic optional field does
    # not make the whole catalog look like it regressed.
    SIGNIFICANT_FIELDS: ClassVar[tuple[str, ...]] = (
        "parameters_total",
        "context_length",
        "licence",
        "architecture",
        "release_date",
    )

    def __post_init__(self) -> None:
        if not self.canonical_id:
            msg = "a model needs a canonical id"
            raise ValueError(msg)
        if self.parameters_total is not None and self.parameters_total <= 0:
            msg = f"parameters_total must be positive, got {self.parameters_total}"
            raise ValueError(msg)

    @property
    def completeness(self) -> float:
        """0.0-1.0 over the fields that matter for comparison."""
        present = sum(
            1 for name in self.SIGNIFICANT_FIELDS if getattr(self, name, None) is not None
        )
        return present / len(self.SIGNIFICANT_FIELDS)

    @property
    def is_complete(self) -> bool:
        return self.completeness == 1.0

    @property
    def missing_fields(self) -> tuple[str, ...]:
        """What a re-enrichment pass should go looking for."""
        return tuple(name for name in self.SIGNIFICANT_FIELDS if getattr(self, name, None) is None)

    def provenance_for(self, field_name: str) -> Provenance | None:
        for entry in self.field_sources:
            if entry.field_name == field_name:
                return entry.provenance
        return None

    @property
    def is_authoritative(self) -> bool:
        """True when nothing significant rests on an inference."""
        return all(
            entry.provenance.method is not ExtractionMethod.INFERRED
            for entry in self.field_sources
            if entry.field_name in self.SIGNIFICANT_FIELDS
        )

    def registered(self) -> Model:
        return replace(self, stage=ModelStage.REGISTERED)

    def superseded(self) -> Model:
        return replace(self, stage=ModelStage.SUPERSEDED)
