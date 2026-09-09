"""The read API over what discovery found.

**Preview, not the published contract.** Phase 12 owns the REST API — versioning, auth,
pagination conventions, error envelopes. These routes exist because a walking skeleton
that cannot be looked at proves nothing (ADR-0023), and they will be replaced. They are
served under `/api` with no version segment precisely so nothing builds against them
believing they are stable.

Read-only, with one exception: `POST /api/discover` triggers a poll, and it is available
only when `ZENITH_DEBUG=true`. An unauthenticated endpoint that causes outbound network
traffic is a facility for someone else to use your egress budget, and authentication is
Phase 12's to deliver. In a deployed environment the scheduler polls, or an operator
runs `zenith admin discover`.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field

from zenith.interfaces.http.dependencies import ContainerDep
from zenith.interfaces.pipeline import DiscoveryPipeline
from zenith.modules.catalog.api import Model, Provider
from zenith.modules.discovery.api import Announcement, Release

router = APIRouter(prefix="/api", tags=["catalog"])

MAX_PAGE_SIZE = 200


class ProvenanceOut(BaseModel):
    field: str
    source_id: str
    trust_tier: str
    method: str
    capture_ref: str | None


class ModelOut(BaseModel):
    canonical_id: str
    name: str
    provider: str
    stage: str
    family: str | None
    architecture: str | None
    parameters_total: int | None
    context_length: int | None
    input_modalities: list[str]
    output_modalities: list[str]
    licence: str | None
    release_date: date | None
    source_url: str | None
    downloads: int | None
    likes: int | None
    completeness: float = Field(description="0-1 over the fields that matter for comparison")
    missing_fields: list[str]
    provenance: list[ProvenanceOut]

    @classmethod
    def of(cls, model: Model) -> ModelOut:
        return cls(
            canonical_id=model.canonical_id,
            name=model.name,
            provider=model.provider_slug,
            stage=model.stage.value,
            family=model.family,
            architecture=model.architecture,
            parameters_total=model.parameters_total,
            context_length=model.context_length,
            input_modalities=list(model.input_modalities),
            output_modalities=list(model.output_modalities),
            licence=model.licence,
            release_date=model.release_date,
            source_url=model.source_url,
            downloads=model.downloads,
            likes=model.likes,
            completeness=round(model.completeness, 3),
            missing_fields=list(model.missing_fields),
            provenance=[
                ProvenanceOut(
                    field=entry.field_name,
                    source_id=entry.provenance.source_id,
                    trust_tier=entry.provenance.trust_tier.value,
                    method=entry.provenance.method.value,
                    capture_ref=entry.provenance.capture_ref,
                )
                for entry in model.field_sources
            ],
        )


class ReleaseOut(BaseModel):
    dedup_key: str
    title: str
    first_detected_at: datetime
    stage: str
    significance: str
    corroborations: int
    sources: list[str]
    model_canonical_id: str | None

    @classmethod
    def of(cls, release: Release) -> ReleaseOut:
        return cls(
            dedup_key=release.dedup_key,
            title=release.title,
            first_detected_at=release.first_detected_at,
            stage=release.stage.value,
            significance=release.significance.value,
            corroborations=release.corroborations,
            sources=sorted(release.sources),
            model_canonical_id=release.model_canonical_id,
        )


class AnnouncementOut(BaseModel):
    """Carries the significance verdict and its reasons.

    Exposed deliberately: a filter that silently drops things is a filter nobody can
    trust when it drops the wrong one. Every rejection is visible here with its cause.
    """

    source_id: str
    external_id: str
    url: str
    title: str
    observed_at: datetime
    event_time: datetime | None
    significance: str
    significance_score: float
    significance_reasons: list[str]
    is_derivative: bool
    capture_ref: str | None
    dedup_key: str | None

    @classmethod
    def of(cls, announcement: Announcement) -> AnnouncementOut:
        return cls(
            source_id=announcement.source_id,
            external_id=announcement.external_id,
            url=announcement.url,
            title=announcement.title,
            observed_at=announcement.observed_at,
            event_time=announcement.event_time,
            significance=announcement.significance.value,
            significance_score=round(announcement.significance_score, 3),
            significance_reasons=list(announcement.significance_reasons),
            is_derivative=announcement.is_derivative,
            capture_ref=announcement.capture_ref,
            dedup_key=announcement.dedup_key,
        )


class ProviderOut(BaseModel):
    slug: str
    canonical_name: str
    kind: str
    huggingface_org: str | None
    aliases: list[str]

    @classmethod
    def of(cls, provider: Provider) -> ProviderOut:
        return cls(
            slug=provider.slug,
            canonical_name=provider.canonical_name,
            kind=provider.kind.value,
            huggingface_org=provider.huggingface_org,
            aliases=sorted(provider.aliases),
        )


class SourceOut(BaseModel):
    source_id: str
    display_name: str
    rung: int
    trust_tier: str
    egress_domain: str
    poll_interval_s: int
    enabled: bool
    last_run_at: datetime | None = None
    last_success_at: datetime | None = None
    consecutive_failures: int = 0
    items_last_run: int = 0
    last_error_class: str | None = None


class CountsOut(BaseModel):
    announcements: int
    releases: int
    models: int
    providers: int


PageLimit = Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)]
PageOffset = Annotated[int, Query(ge=0)]


@router.get("/counts", summary="How much has been discovered")
async def counts(container: ContainerDep) -> CountsOut:
    discovery = container.require_discovery()
    catalog = container.require_catalog()
    announcements, releases = await discovery.counts()
    return CountsOut(
        announcements=announcements,
        releases=releases,
        models=await catalog.count_models(),
        providers=len(await catalog.list_providers()),
    )


@router.get("/models", summary="Catalogued models, newest first")
async def list_models(
    container: ContainerDep,
    limit: PageLimit = 50,
    offset: PageOffset = 0,
    provider: str | None = None,
) -> list[ModelOut]:
    models = await container.require_catalog().list_models(
        limit=limit, offset=offset, provider_slug=provider
    )
    return [ModelOut.of(model) for model in models]


@router.get("/models/{canonical_id:path}", summary="One model, with per-field provenance")
async def get_model(container: ContainerDep, canonical_id: str) -> ModelOut:
    model = await container.require_catalog().get_model(canonical_id)
    if model is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="model not found")
    return ModelOut.of(model)


@router.get("/releases", summary="Deduplicated releases, newest first")
async def list_releases(
    container: ContainerDep, limit: PageLimit = 50, offset: PageOffset = 0
) -> list[ReleaseOut]:
    releases = await container.require_discovery().recent_releases(limit=limit, offset=offset)
    return [ReleaseOut.of(release) for release in releases]


@router.get("/announcements", summary="Raw announcements, including filtered ones")
async def list_announcements(
    container: ContainerDep, limit: PageLimit = 50, offset: PageOffset = 0
) -> list[AnnouncementOut]:
    items = await container.require_discovery().recent_announcements(limit=limit, offset=offset)
    return [AnnouncementOut.of(item) for item in items]


@router.get("/providers", summary="Known providers")
async def list_providers(container: ContainerDep) -> list[ProviderOut]:
    return [
        ProviderOut.of(provider) for provider in await container.require_catalog().list_providers()
    ]


@router.get("/sources", summary="Connectors and their operational state")
async def list_sources(container: ContainerDep) -> list[SourceOut]:
    discovery = container.require_discovery()
    status_by_source = {run.source_id: run for run in await discovery.connector_status()}

    out: list[SourceOut] = []
    for source in discovery.sources():
        run = status_by_source.get(source.source_id)
        out.append(
            SourceOut(
                source_id=source.source_id,
                display_name=source.display_name,
                rung=int(source.rung),
                trust_tier=source.trust_tier.value,
                egress_domain=source.egress_domain,
                poll_interval_s=source.poll_interval_s,
                enabled=source.enabled,
                last_run_at=run.last_run_at if run else None,
                last_success_at=run.last_success_at if run else None,
                consecutive_failures=run.consecutive_failures if run else 0,
                items_last_run=run.items_last_run if run else 0,
                last_error_class=run.last_error_class if run else None,
            )
        )
    return out


class DiscoverResult(BaseModel):
    ok: bool
    summary: str
    items_seen: int
    announcements_new: int
    releases_opened: int
    models_registered: int
    filtered_out: int
    failures: list[str]


@router.post("/discover", summary="Trigger a poll now (debug builds only)")
async def discover(
    container: ContainerDep,
    source: str | None = None,
    limit: PageLimit = 50,
) -> DiscoverResult:
    """Fetches from the live internet. Gated on debug for that reason."""
    if not container.settings.runtime.debug:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=(
                "manual discovery is available only in debug builds; use `zenith admin discover`"
            ),
        )

    pipeline = DiscoveryPipeline(
        discovery=container.require_discovery(),
        catalog=container.require_catalog(),
        clock=container.clock,
        delivery=container.delivery,
        max_notifications=container.settings.delivery.max_per_cycle,
    )
    try:
        result = await pipeline.run(source_id=source, limit=limit)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return DiscoverResult(
        ok=result.ok,
        summary=result.summary(),
        items_seen=result.items_seen,
        announcements_new=result.announcements_new,
        releases_opened=result.releases_opened,
        models_registered=result.models_registered,
        filtered_out=result.filtered_out,
        failures=list(result.failures),
    )
