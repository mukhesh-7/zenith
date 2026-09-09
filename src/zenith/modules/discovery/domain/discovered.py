"""What a connector yields: one candidate artifact, already parsed, not yet judged.

Primitives only. This is the contract between a connector (infrastructure, which knows
what JSON looks like) and the use case (application, which knows what a release is), so
it must not carry a source's payload shape across that boundary.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from zenith.modules.discovery.domain.significance import SignificanceSignals


@dataclass(frozen=True, slots=True)
class DiscoveredItem:
    """One repository, feed entry, or page, as the connector understood it.

    `capture_ref` and `payload_hash` are populated by the connector *before* it parses,
    because the capture must exist before the announcement row is written (ADR-0013).
    An item arriving here without them is a bug in the connector, and the use case
    refuses it rather than writing an untraceable announcement.
    """

    external_id: str
    url: str
    title: str
    payload_hash: str
    capture_ref: str
    owner: str
    repo_name: str
    event_time: datetime | None = None
    tags: tuple[str, ...] = ()
    downloads: int = 0
    likes: int = 0
    licence_raw: str | None = None
    architecture: str | None = None
    context_length: int | None = None
    parameters_total: int | None = None
    is_private: bool = False
    is_gated: bool = False
    has_base_model: bool = False
    extra_names: tuple[str, ...] = field(default_factory=tuple)

    @property
    def signals(self) -> SignificanceSignals:
        return SignificanceSignals(
            name=self.external_id,
            tags=self.tags,
            downloads=self.downloads,
            likes=self.likes,
            has_base_model=self.has_base_model,
            is_private=self.is_private,
            is_gated=self.is_gated,
        )
