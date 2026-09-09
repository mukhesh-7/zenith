"""What a source declares about itself.

Every connector states its identity, rung, trust tier, cadence and the domain it
fetches from. The last one is not decoration: the egress allowlist is assembled from
these declarations, so a connector cannot reach a host it never declared.
"""

from __future__ import annotations

from dataclasses import dataclass

from zenith.shared.kernel.provenance import SourceRung, TrustTier


@dataclass(frozen=True, slots=True)
class SourceDescriptor:
    """A connector's declared capabilities. → Connector Framework."""

    source_id: str
    display_name: str
    rung: SourceRung
    trust_tier: TrustTier
    egress_domain: str
    poll_interval_s: int
    terms_url: str | None = None
    requires_auth: bool = False
    enabled: bool = True

    def __post_init__(self) -> None:
        if not self.source_id:
            msg = "a source needs an id"
            raise ValueError(msg)
        if self.poll_interval_s <= 0:
            msg = f"{self.source_id}: poll_interval_s must be positive"
            raise ValueError(msg)
        if not self.egress_domain:
            msg = (
                f"{self.source_id}: a source must declare the domain it fetches from, "
                "because the egress allowlist is built from these declarations"
            )
            raise ValueError(msg)
