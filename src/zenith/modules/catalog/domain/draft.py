"""The catalog's input contract.

Primitives, deliberately. Discovery must be able to hand the catalog what it found
without the two modules sharing a type, because they are independent modules (R4) and a
shared entity between them would be a boundary violation wearing a helpful face.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from zenith.shared.kernel.provenance import TrustTier


@dataclass(frozen=True, slots=True)
class ModelDraft:
    """Raw, un-normalised metadata about one model, as some source stated it.

    Every field is what the source said, not what we believe. Normalisation and the
    decision about what is trustworthy happen inside the catalog, where the rules live.
    """

    source_id: str
    trust_tier: TrustTier
    retrieved_at: datetime
    owner: str
    repo_name: str
    url: str
    capture_ref: str | None = None
    tags: tuple[str, ...] = ()
    licence_raw: str | None = None
    architecture: str | None = None
    context_length_raw: int | None = None
    parameters_declared: int | None = None
    release_date: date | None = None
    downloads: int | None = None
    likes: int | None = None
    is_derivative: bool = False

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.repo_name}"
