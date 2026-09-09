"""The discovery → catalog pipeline.

This is a driving adapter, and it lives here rather than inside either module for a
structural reason: contract R4 makes the eight modules independent, so discovery cannot
import catalog and catalog cannot import discovery. Something outside both has to hold
the wire, and the composition root hands that something the two module APIs.

What it is allowed to do: call one module, translate the result, call the next. What it
is not allowed to do: decide anything. Every rule about what is significant, what
deduplicates, and how a parameter count is read lives in a domain layer. If a branch
here starts encoding a domain rule, it belongs in a module.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from zenith.modules.catalog.api import CatalogService, Model, ModelDraft
from zenith.modules.competition.api import ComparisonSubject
from zenith.modules.delivery.api import DeliveryService, ReleaseSummary
from zenith.modules.discovery.api import (
    DiscoveredItem,
    DiscoveryService,
    PollOutcome,
    SourceDescriptor,
    classify_signals,
)
from zenith.shared.kernel.clock import Clock
from zenith.shared.observability.context import correlation_scope
from zenith.shared.observability.logging import get_logger

_log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class PipelineResult:
    """What one full cycle produced, for the caller and the operator surface."""

    outcomes: tuple[PollOutcome, ...] = ()
    models_registered: int = 0
    notifications_sent: int = 0
    failures: tuple[str, ...] = ()

    @property
    def items_seen(self) -> int:
        return sum(outcome.items_seen for outcome in self.outcomes)

    @property
    def announcements_new(self) -> int:
        return sum(outcome.announcements_new for outcome in self.outcomes)

    @property
    def releases_opened(self) -> int:
        return sum(outcome.releases_opened for outcome in self.outcomes)

    @property
    def filtered_out(self) -> int:
        return sum(outcome.filtered_out for outcome in self.outcomes)

    @property
    def ok(self) -> bool:
        return not self.failures

    def summary(self) -> str:
        base = (
            f"{self.items_seen} seen · {self.announcements_new} new · "
            f"{self.releases_opened} releases · {self.models_registered} models · "
            f"{self.filtered_out} filtered"
        )
        return base + (f" · {self.notifications_sent} notified" if self.notifications_sent else "")


def to_draft(
    item: DiscoveredItem, descriptor: SourceDescriptor, *, retrieved_at: datetime
) -> ModelDraft:
    """Translate a discovery result into a catalog input.

    A mapping, not a decision. Nothing here interprets a value — `licence_raw` stays raw
    and `parameters_declared` stays `None` when the source did not declare one, because
    reading a size out of a repository name is the catalog's job and it records that as
    derived rather than declared.
    """
    return ModelDraft(
        source_id=descriptor.source_id,
        trust_tier=descriptor.trust_tier,
        retrieved_at=retrieved_at,
        owner=item.owner,
        repo_name=item.repo_name,
        url=item.url,
        capture_ref=item.capture_ref,
        tags=item.tags,
        licence_raw=item.licence_raw,
        architecture=item.architecture,
        context_length_raw=item.context_length,
        parameters_declared=item.parameters_total,
        release_date=item.event_time.date() if item.event_time is not None else None,
        downloads=item.downloads,
        likes=item.likes,
    )


def to_subject(model: Model) -> ComparisonSubject:
    """Catalog model → comparison subject. A mapping across a module boundary (R4)."""
    return ComparisonSubject(
        canonical_id=model.canonical_id,
        name=model.name,
        provider=model.provider_slug,
        parameters_total=model.parameters_total,
        context_length=model.context_length,
        licence=model.licence,
        architecture=model.architecture,
        family=model.family,
        input_modalities=model.input_modalities,
        output_modalities=model.output_modalities,
        release_date=model.release_date.isoformat() if model.release_date else None,
        downloads=model.downloads,
        likes=model.likes,
        completeness=model.completeness,
        source_url=model.source_url,
    )


def to_summary(model: Model, *, significance: str, corroborations: int) -> ReleaseSummary:
    """Catalog model → notification summary. Also a boundary mapping."""
    return ReleaseSummary(
        name=model.name,
        provider=model.provider_slug,
        url=model.source_url,
        parameters_total=model.parameters_total,
        context_length=model.context_length,
        licence=model.licence,
        architecture=model.architecture,
        modalities=model.output_modalities,
        significance=significance,
        corroborations=corroborations,
    )


class DiscoveryPipeline:
    """Poll every source, then catalogue what survived the significance filter."""

    def __init__(
        self,
        *,
        discovery: DiscoveryService,
        catalog: CatalogService,
        clock: Clock,
        delivery: DeliveryService | None = None,
        max_notifications: int = 10,
    ) -> None:
        self._discovery = discovery
        self._catalog = catalog
        self._clock = clock
        self._delivery = delivery
        self._max_notifications = max_notifications

    async def run(self, *, source_id: str | None = None, limit: int = 50) -> PipelineResult:
        with correlation_scope():
            outcomes: tuple[PollOutcome, ...]
            if source_id is not None:
                outcomes = (await self._discovery.poll_source(source_id, limit=limit),)
            else:
                outcomes = await self._discovery.poll_all(limit=limit)

            by_source = {source.source_id: source for source in self._discovery.sources()}
            registered = 0
            registered_models: list[tuple[Model, str, int]] = []
            failures: list[str] = []

            for outcome in outcomes:
                if not outcome.ok:
                    failures.append(f"{outcome.source_id}: {outcome.error_class}")
                    continue

                descriptor = by_source.get(outcome.source_id)
                if descriptor is None:
                    continue

                models_here, failed_here = await self._catalogue(outcome, descriptor)
                registered += len(models_here)
                registered_models.extend(models_here)
                failures.extend(failed_here)

            notified = await self._announce(registered_models)

            result = PipelineResult(
                outcomes=outcomes,
                models_registered=registered,
                notifications_sent=notified,
                failures=tuple(failures),
            )
            _log.info("pipeline.complete", summary=result.summary(), failures=len(failures))
            return result

    async def _announce(self, models: list[tuple[Model, str, int]]) -> int:
        """Tell someone, if a channel is configured and the rule permits it.

        Notification failures never fail the pipeline: the models are already
        catalogued, and losing that work because Discord was briefly unreachable would
        be a much worse outcome than a missed message.
        """
        if self._delivery is None or not self._delivery.enabled or not models:
            return 0

        summaries = [
            to_summary(model, significance=significance, corroborations=corroborations)
            # Newest first, capped: a source that suddenly returns a thousand models
            # must not become a thousand messages before anyone notices.
            for model, significance, corroborations in models[: self._max_notifications]
        ]
        try:
            outcome = await self._delivery.announce(summaries)
        except Exception as exc:  # noqa: BLE001
            _log.warning("pipeline.notify.failed", error=f"{type(exc).__name__}: {exc}")
            return 0
        return outcome.sent

    async def _catalogue(
        self, outcome: PollOutcome, descriptor: SourceDescriptor
    ) -> tuple[list[tuple[Model, str, int]], list[str]]:
        registered: list[tuple[Model, str, int]] = []
        failures: list[str] = []
        retrieved_at = self._clock.now()

        for item in outcome.accepted:
            # One model at a time: a single malformed repository must not cost the whole
            # cycle, which is the same fault-isolation rule the connectors follow one
            # level up.
            try:
                model = await self._catalog.register(
                    to_draft(item, descriptor, retrieved_at=retrieved_at)
                )
            except Exception as exc:  # noqa: BLE001
                _log.warning(
                    "pipeline.register.failed",
                    source=outcome.source_id,
                    external_id=item.external_id,
                    error=f"{type(exc).__name__}: {exc}",
                )
                failures.append(f"{item.external_id}: {type(exc).__name__}")
            else:
                verdict = classify_signals(item.signals)
                registered.append((model, verdict.significance.value, 1))

        return registered, failures
