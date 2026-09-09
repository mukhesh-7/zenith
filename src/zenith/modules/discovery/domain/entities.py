"""Discovery entities: Announcement and Release.

The distinction between them is the one this project most insists on. Six sources
announcing one model produce **six announcements and one release**. Collapsing them
early floods the feed with duplicates; collapsing them wrongly silently merges two
different models, which is worse and much harder to notice.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum

from zenith.modules.discovery.domain.significance import Significance
from zenith.shared.kernel.provenance import TrustTier


class DedupStatus(StrEnum):
    """`PRIMARY` is the announcement a release is anchored to; `CORROBORATING` is a
    later one describing the same release. Nothing is ever `DISCARDED` — that value
    does not exist, deliberately."""

    UNRESOLVED = "unresolved"
    PRIMARY = "primary"
    CORROBORATING = "corroborating"


class ReleaseStage(StrEnum):
    CANDIDATE = "candidate"
    CONFIRMED = "confirmed"
    PROCESSED = "processed"


def content_hash(payload: bytes) -> str:
    """Content addressing for captures and for cheap exact-duplicate detection.

    sha256 rather than a faster hash because these identifiers are stored, referenced
    from the database, and used to decide that two fetches are the same object; a
    collision here is a silently wrong merge.
    """
    return hashlib.sha256(payload).hexdigest()


@dataclass(frozen=True, slots=True)
class Announcement:
    """One artifact from one source that *may* describe a release.

    Three timestamps, all needed and all different:

    * `event_time` — when the source says the thing happened.
    * `observed_at` — when we fetched it.
    * `recorded_at` — when we wrote it down.

    Conflating them makes "was this late, or old?" unanswerable, which is the first
    question asked when a release shows up a week after everyone else reported it.
    """

    source_id: str
    external_id: str
    url: str
    title: str
    trust_tier: TrustTier
    observed_at: datetime
    recorded_at: datetime
    content_hash: str
    capture_ref: str | None = None
    event_time: datetime | None = None
    significance: Significance = Significance.MARGINAL
    significance_score: float = 0.0
    significance_reasons: tuple[str, ...] = ()
    is_derivative: bool = False
    dedup_status: DedupStatus = DedupStatus.UNRESOLVED
    dedup_key: str | None = None

    def __post_init__(self) -> None:
        if not self.external_id:
            msg = f"{self.source_id}: an announcement needs a stable external id"
            raise ValueError(msg)
        if not self.content_hash:
            msg = f"{self.source_id}/{self.external_id}: content hash is required"
            raise ValueError(msg)

    @property
    def identity(self) -> str:
        """Globally unique within the platform: the source scopes the source's own id."""
        return f"{self.source_id}:{self.external_id}"

    @property
    def is_capture_backed(self) -> bool:
        """No parser reads a network response directly; it reads a capture (ADR-0013).

        An announcement without a capture reference is one whose claims cannot be traced
        back to bytes, so it cannot be replayed, audited, or debugged.
        """
        return bool(self.capture_ref)

    def resolved_to(self, dedup_key: str, *, status: DedupStatus) -> Announcement:
        return replace(self, dedup_key=dedup_key, dedup_status=status)


@dataclass(frozen=True, slots=True)
class Release:
    """The canonical event of a model version becoming available.

    `corroborations` counts *independent* witnesses only. An aggregator restating a
    press release is not a second witness, and counting it as one turns a single
    unverified claim into a confident-looking one.
    """

    dedup_key: str
    title: str
    first_detected_at: datetime
    stage: ReleaseStage = ReleaseStage.CANDIDATE
    model_canonical_id: str | None = None
    announcement_identities: tuple[str, ...] = ()
    corroborations: int = 0
    significance: Significance = Significance.MARGINAL
    correlation_id: str | None = None
    sources: frozenset[str] = field(default_factory=frozenset)

    def __post_init__(self) -> None:
        if not self.dedup_key:
            msg = "a release needs a dedup key"
            raise ValueError(msg)

    @classmethod
    def from_announcement(
        cls, announcement: Announcement, *, correlation_id: str | None
    ) -> Release:
        if announcement.dedup_key is None:
            msg = f"{announcement.identity}: cannot open a release before deduplication"
            raise ValueError(msg)
        return cls(
            dedup_key=announcement.dedup_key,
            title=announcement.title,
            first_detected_at=announcement.observed_at,
            announcement_identities=(announcement.identity,),
            corroborations=1 if announcement.trust_tier.counts_as_corroboration else 0,
            significance=announcement.significance,
            correlation_id=correlation_id,
            sources=frozenset({announcement.source_id}),
        )

    def corroborated_by(self, announcement: Announcement) -> Release:
        """Attach a second sighting. Idempotent: re-seeing the same announcement, which
        happens on every poll cycle, must not inflate the count."""
        if announcement.identity in self.announcement_identities:
            return self
        independent = (
            announcement.trust_tier.counts_as_corroboration
            and announcement.source_id not in self.sources
        )
        return replace(
            self,
            announcement_identities=(*self.announcement_identities, announcement.identity),
            corroborations=self.corroborations + (1 if independent else 0),
            sources=self.sources | {announcement.source_id},
            # A second independent source is what turns a candidate into a confirmation.
            stage=ReleaseStage.CONFIRMED
            if independent and self.stage is ReleaseStage.CANDIDATE
            else self.stage,
        )

    def linked_to(self, model_canonical_id: str) -> Release:
        return replace(self, model_canonical_id=model_canonical_id, stage=ReleaseStage.PROCESSED)
