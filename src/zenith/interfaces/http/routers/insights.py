"""Comparison and notification routes.

Separate from the catalog router because they depend on different modules. A route whose
module was never wired would raise on every call, and a 500 is a worse answer than an
honest 404 — so each router is registered only where the modules it needs exist.

Preview, like the rest of `/api`: Phase 12 owns the published contract.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel

from zenith.interfaces.http.dependencies import ContainerDep
from zenith.interfaces.http.routers.catalog import ModelOut
from zenith.interfaces.pipeline import to_subject
from zenith.modules.catalog.api import Model
from zenith.modules.competition.api import MAX_SUBJECTS, MIN_SUBJECTS, Comparison
from zenith.modules.delivery.api import Notification

router = APIRouter(prefix="/api", tags=["insights"])

MAX_PAGE_SIZE = 200
PageLimit = Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)]
PageOffset = Annotated[int, Query(ge=0)]


class ComparisonCellOut(BaseModel):
    canonical_id: str
    value: str | None
    is_extreme: bool


class ComparisonRowOut(BaseModel):
    field: str
    label: str
    direction: str
    differs: bool
    comparable: bool
    incomparable_reason: str | None
    cells: list[ComparisonCellOut]


class ComparisonOut(BaseModel):
    """Specifications, never a verdict.

    `caveats` is part of the payload rather than the documentation because a caveat
    nobody sees is a caveat that does not exist, and this comparison is easy to mistake
    for a quality judgement it cannot make.
    """

    subjects: list[ModelOut]
    rows: list[ComparisonRowOut]
    caveats: list[str]
    differing_rows: int
    comparable_rows: int

    @classmethod
    def of(cls, comparison: Comparison, models: list[Model]) -> ComparisonOut:
        return cls(
            subjects=[ModelOut.of(model) for model in models],
            rows=[
                ComparisonRowOut(
                    field=row.field_name,
                    label=row.label,
                    direction=row.direction.value,
                    differs=row.differs,
                    comparable=row.comparable,
                    incomparable_reason=row.incomparable_reason,
                    cells=[
                        ComparisonCellOut(
                            canonical_id=cell.canonical_id,
                            value=cell.value,
                            is_extreme=cell.is_extreme,
                        )
                        for cell in row.cells
                    ],
                )
                for row in comparison.rows
            ],
            caveats=list(comparison.caveats),
            differing_rows=comparison.differing_rows,
            comparable_rows=comparison.comparable_rows,
        )


@router.get("/compare", summary="Compare two or more models side by side")
async def compare_models(container: ContainerDep, ids: str) -> ComparisonOut:
    """`ids` is a comma-separated list of canonical ids."""
    wanted = [part.strip() for part in ids.split(",") if part.strip()]
    if not (MIN_SUBJECTS <= len(wanted) <= MAX_SUBJECTS):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"select between {MIN_SUBJECTS} and {MAX_SUBJECTS} models; got {len(wanted)}",
        )

    catalog = container.require_catalog()
    models: list[Model] = []
    for canonical_id in wanted:
        model = await catalog.get_model(canonical_id)
        if model is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=f"unknown model: {canonical_id}"
            )
        models.append(model)

    comparison = container.require_competition().compare([to_subject(m) for m in models])
    return ComparisonOut.of(comparison, models)


# ── Notifications ────────────────────────────────────────────────────────────


class NotificationOut(BaseModel):
    release_key: str
    channel: str
    title: str
    state: str
    attempts: int
    created_at: datetime | None
    sent_at: datetime | None
    last_error: str | None
    suppressed_reason: str | None

    @classmethod
    def of(cls, notification: Notification) -> NotificationOut:
        return cls(
            release_key=notification.release_key,
            channel=notification.channel.value,
            title=notification.title,
            state=notification.state.value,
            attempts=notification.attempts,
            created_at=notification.created_at,
            sent_at=notification.sent_at,
            last_error=notification.last_error,
            suppressed_reason=notification.suppressed_reason,
        )


class NotificationStatusOut(BaseModel):
    enabled: bool
    channels: list[str]
    min_significance: str
    include_derivatives: bool
    quiet: bool
    counts: dict[str, int]


@router.get("/notifications", summary="What has been sent, suppressed, or failed")
async def list_notifications(
    container: ContainerDep, limit: PageLimit = 50, offset: PageOffset = 0
) -> list[NotificationOut]:
    delivery = container.require_delivery()
    return [NotificationOut.of(n) for n in await delivery.recent(limit=limit, offset=offset)]


@router.get("/notifications/status", summary="Which channels are configured")
async def notification_status(container: ContainerDep) -> NotificationStatusOut:
    """Names the configured channels. Never the credentials that configure them."""
    delivery = container.require_delivery()
    settings = container.settings.delivery
    return NotificationStatusOut(
        enabled=delivery.enabled,
        channels=list(delivery.channels),
        min_significance=settings.min_significance,
        include_derivatives=settings.include_derivatives,
        quiet=settings.quiet,
        counts=await delivery.counts(),
    )


class TestMessageResult(BaseModel):
    ok: bool
    summary: str
    sent: int
    failed: int
    channels: list[str]
    failures: list[str]


@router.post("/notifications/test", summary="Send a test message (debug builds only)")
async def send_test_notification(container: ContainerDep) -> TestMessageResult:
    """Gated like `/api/discover`: it causes outbound traffic on an unauthenticated
    endpoint. Outside debug, use `zenith admin notify --test`."""
    if not container.settings.runtime.debug:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="test notifications are debug-only; use `zenith admin notify --test`",
        )
    outcome = await container.require_delivery().send_test()
    return TestMessageResult(
        ok=outcome.ok,
        summary=outcome.summary(),
        sent=outcome.sent,
        failed=outcome.failed,
        channels=list(outcome.channels),
        failures=list(outcome.errors),
    )
