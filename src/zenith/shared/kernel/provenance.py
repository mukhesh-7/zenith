"""Where a fact came from, and how much that is worth.

Both the discovery and catalog modules need this vocabulary and neither may import the
other (R4), so it lives in the kernel — which is also the only place the domain layer is
allowed to see.

Trust and fragility are deliberately separate types. A vendor blog is trivial to fetch
and biased; an independent leaderboard may be fragile to scrape and highly trustworthy.
One enum covering both would force a wrong answer in one direction or the other.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import IntEnum, StrEnum


class TrustTier(StrEnum):
    """How much a source's claims are worth. → ADR-0016."""

    OFFICIAL = "t1"
    INDEPENDENT = "t2"
    AGGREGATOR = "t3"
    COMMUNITY = "t4"

    @property
    def counts_as_corroboration(self) -> bool:
        """An aggregator restating someone else's data is not a second witness.

        Two aggregators copying one press release look like independent confirmation
        and are not; treating them as such is how a wrong number becomes a confident
        wrong number.
        """
        return self in (TrustTier.OFFICIAL, TrustTier.INDEPENDENT)


class SourceRung(IntEnum):
    """How the bytes are obtained. Lower is less fragile. → ADR-0016.

    A connector that silently escalates a rung is a defect: escalation is a
    configuration and review decision, because rung 4 costs ~700 MB of Chromium and a
    different failure profile than rung 1.
    """

    API = 1
    FEED = 2
    STATIC_HTML = 3
    BROWSER = 4


class ExtractionMethod(StrEnum):
    """How a specific field was obtained, recorded per field.

    `DECLARED` is the source stating it outright; `DERIVED` is us computing it from
    something the source stated; `INFERRED` is a guess and is never authoritative.
    """

    DECLARED = "declared"
    DERIVED = "derived"
    INFERRED = "inferred"


@dataclass(frozen=True, slots=True)
class Provenance:
    """The audit trail for one fact: who said it, how we got it, and from which bytes.

    `capture_ref` points at the stored response the fact was parsed from. Without it a
    claim cannot be traced back to the bytes that produced it, which is the whole reason
    raw capture exists (ADR-0013).
    """

    source_id: str
    trust_tier: TrustTier
    method: ExtractionMethod
    retrieved_at: datetime
    capture_ref: str | None = None

    @property
    def is_authoritative(self) -> bool:
        return (
            self.method is not ExtractionMethod.INFERRED and self.trust_tier.counts_as_corroboration
        )
